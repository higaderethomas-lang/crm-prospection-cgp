"""Modèles de mails du process de vente et signature du CGP.

Chaque CGP écrit sa signature et réécrit ses modèles de mails. Ce module est
le CHEMIN UNIQUE de composition : la file automatique comme le bloc manuel du
front passent par lui. Avant
lui, les textes vivaient en deux exemplaires codés en dur (back et front) ;
les rendre éditables sans régler ça aurait produit un troisième exemplaire.

Résolution, deux étages seulement :

1. le modèle du CGP pour cette clé (`template_mail`), s'il existe ;
2. le texte par défaut du code (`app/services/mails_rdv.py`, PROCESS DE
   VENTE).

Les défauts ne sont JAMAIS recopiés en base à la migration ni à la première
lecture : un CGP qui n'a rien touché suit toujours la dernière version des
textes actés, et « personnalisé » se lit à l'existence de la ligne.

La signature suit la même règle : `utilisateur.signature_mail` si elle est
renseignée, sinon la signature calculée du PROCESS DE VENTE (« Prénom NOM /
Conseiller en gestion de patrimoine / téléphone »).
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.emails import TemplateMail
from app.models.organisation import Utilisateur
from app.services import mail_html, mentions_legales, signature_html
from app.services.mails_rdv import (
    TEMPLATE_RAPPEL_VEILLE,
    TEMPLATES_CONFIRMATION,
    nom_complet,
    rendre,
    signature_cgp,
)

# Les variables PROPOSÉES à l'écran d'édition, avec leur sens. Ordre
# d'affichage : celui de la déclaration. La liste blanche de la VALIDATION
# est `VARIABLES_ACCEPTEES` ci-dessous, qui y ajoute les noms hérités : un
# `{dat}` enregistré partirait tel quel chez le client, personne ne le
# verrait avant lui.
VARIABLES: dict[str, str] = {
    "{bonjour_prenom}": (
        "Écrit « Bonjour Prénom, » avec le prénom du client, ou "
        "« Bonjour, » quand son prénom est inconnu."
    ),
    "{date}": (
        "La date du rendez-vous en toutes lettres, avec l'heure quand elle "
        "est connue : « 20 août 2026 à 14h30 »."
    ),
    "{lien_depot}": (
        "Le lien du portail sur lequel le client dépose ses pièces. Sans "
        "lien disponible, la ligne entière disparaît du mail."
    ),
    "{signature}": "Votre signature de mail, telle que réglée ci-dessus.",
}

# Variables COMPRISES à la substitution mais plus PROPOSÉES :
# `{salutation}` s'appelle `{bonjour_prenom}` depuis le renommage, et des
# modèles enregistrés par des CGP la portent encore en base. Elle reste donc
# acceptée à l'enregistrement - sinon un CGP qui rouvre son modèle d'hier et
# le réenregistre sans y toucher se prendrait un 422 - et substituée au rendu
# (`mails_rdv.rendre`). Elle ne s'affiche PAS à l'écran : une seule variable
# est proposée pour un seul effet.
VARIABLES_HERITEES: dict[str, str] = {
    "{salutation}": "Ancien nom de {bonjour_prenom}, toujours compris.",
}

# La liste blanche de la VALIDATION, plus large que celle de l'AFFICHAGE.
VARIABLES_ACCEPTEES: dict[str, str] = VARIABLES | VARIABLES_HERITEES

# Une clé par mail que le CGP peut réécrire : les trois confirmations d'étape
# et le rappel de la veille. Les relances de pièces ne sont PAS
# éditables : leurs corps se
# composent avec la liste des pièces manquantes du moment
# (`app/services/relances_pieces.py`), un texte libre ne saurait pas où la
# poser.
CLES: tuple[str, ...] = (
    "r_moins_1", "r0", "r1", "r2", "r_sign", "rappel_veille",
)

LIBELLES: dict[str, str] = {
    "r_moins_1": "Confirmation du R-1 (prise de contact)",
    "r0": "Confirmation du R0 (bilan patrimonial)",
    "r1": "Confirmation du R1 (préconisation)",
    "r2": "Confirmation du R2 (mise en place)",
    "r_sign": "Confirmation du Rsign (souscription)",
    "rappel_veille": "Rappel de la veille (toutes étapes)",
}

DEFAUTS: dict[str, dict[str, str]] = {
    **TEMPLATES_CONFIRMATION,
    "rappel_veille": TEMPLATE_RAPPEL_VEILLE,
}

# Longueurs de garde : un objet tient sur une ligne d'en-tête, un corps de
# mail de rendez-vous ne fait pas un roman. Bornées pour ne pas laisser un
# collage accidentel remplir la colonne (et le mail).
LONGUEUR_OBJET_MAX = 200
LONGUEUR_CORPS_MAX = 10000
LONGUEUR_SIGNATURE_MAX = 500

_VARIABLE = re.compile(r"\{[^{}]*\}")


class VariablesInconnues(Exception):
    """Un texte enregistré porte des `{...}` que le rendu ne sait pas
    remplacer : ils partiraient EN CLAIR chez le client."""

    def __init__(self, inconnues: list[str]) -> None:
        super().__init__(", ".join(inconnues))
        self.inconnues = inconnues


@dataclass(frozen=True)
class ModeleResolu:
    cle: str
    libelle: str
    objet: str
    corps: str
    personnalise: bool
    maj_le: datetime | None


@dataclass(frozen=True)
class SignatureResolue:
    texte: str
    personnalisee: bool
    # Ce qui part dans la partie HTML du mail. Toujours renseigné : à
    # défaut de signature structurée, c'est le texte converti. Le HTML n'est
    # JAMAIS stocké, il se recalcule des champs à chaque lecture.
    html: str
    # Les champs de la signature structurée, ou None. Sert l'écran d'édition
    # jamais le rendu : le rendu passe par `html` et `texte`.
    # ATTENTION : ce sont les champs TELS QU'ILS SONT EN BASE. Les mentions
    # légales héritées du cabinet n'y sont pas : elles ne s'écrivent
    # jamais dans la colonne, sinon elles seraient figées.
    structuree: dict | None = None
    # Les mentions légales composées du CABINET de ce CGP, ""
    # quand son cabinet n'en donne aucune. Servies à l'écran des Réglages
    # pour dire d'où viennent les mentions qu'il n'a pas saisies.
    mentions_cabinet: str = ""


def variables_inconnues(texte: str, autorisees: dict[str, str]) -> list[str]:
    """Les `{...}` du texte que `autorisees` ne couvre pas, dans l'ordre
    d'apparition, sans doublon."""
    inconnues: list[str] = []
    for trouve in _VARIABLE.findall(texte):
        if trouve not in autorisees and trouve not in inconnues:
            inconnues.append(trouve)
    return inconnues


def verifier_variables(objet: str, corps: str) -> None:
    """Lève `VariablesInconnues` si l'un des deux textes porte une variable
    que le rendu ne remplacerait pas. L'OBJET n'en accepte AUCUNE : il ne
    passe pas par la substitution, il est seulement préfixé des deux noms
    (« {client} et {CGP} - {objet} »)."""
    inconnues = variables_inconnues(objet, {}) + variables_inconnues(
        corps, VARIABLES_ACCEPTEES
    )
    if inconnues:
        raise VariablesInconnues(inconnues)


def verifier_signature(texte: str) -> None:
    """Une signature n'accepte AUCUNE variable : elle est ce qui remplace
    `{signature}`, et le résultat d'un remplacement n'est pas relu. Un
    `{date}` posé là partirait en clair."""
    inconnues = variables_inconnues(texte, {})
    if inconnues:
        raise VariablesInconnues(inconnues)


def signature_resolue(
    session: SessionSql, utilisateur: Utilisateur | None
) -> SignatureResolue:
    """La signature à poser à la place de `{signature}` pour ce CGP, dans
    ses DEUX représentations : le texte et le HTML.

    TROIS étages, du plus explicite au repli :

    1. la signature STRUCTURÉE (champs remplis à l'écran) : le HTML est
       assemblé des champs, et le texte s'en DÉRIVE - jamais saisi deux
       fois, donc jamais divergent ;
    2. la signature libre en texte : le HTML en est la conversion ;
    3. la signature calculée du PROCESS DE VENTE.

    Les MENTIONS LÉGALES manquantes de l'étage 1 sont reprises du cabinet :
    elles sont une obligation réglementaire commune à tous ses
    conseillers, et la fiche du cabinet les porte déjà. C'est un DÉFAUT :
    un CGP qui a écrit les siennes les garde, et l'héritage ne s'écrit
    jamais en base - il se recompose à chaque lecture, comme le HTML.

    Utilisateur inconnu (ligne historique sans expéditeur) : la signature
    calculée reste utilisable, seule la ligne du titre en sort."""
    mentions_cabinet = mentions_legales.pour_utilisateur(session, utilisateur)
    structuree = (utilisateur.signature_structuree or None) if utilisateur else None
    if structuree and structuree.get("nom"):
        champs = structuree
        if not (structuree.get("mentions_legales") or "").strip():
            # Une COPIE : `structuree` reste ce que la base porte, et c'est
            # elle qui repart vers le formulaire. Muter le dict d'origine
            # ferait écrire les mentions héritées dans la colonne JSONB à la
            # première sauvegarde du CGP, donc les figerait.
            champs = dict(structuree, mentions_legales=mentions_cabinet)
        return SignatureResolue(
            signature_html.en_texte(champs),
            True,
            signature_html.assembler(champs),
            structuree,
            mentions_cabinet,
        )
    libre = (utilisateur.signature_mail or "") if utilisateur else ""
    if libre.strip():
        return SignatureResolue(
            libre.strip(),
            True,
            mail_html.texte_vers_html(libre.strip()),
            None,
            mentions_cabinet,
        )
    nom = nom_complet(utilisateur.prenom, utilisateur.nom) if utilisateur else ""
    calculee = signature_cgp(nom, utilisateur.telephone if utilisateur else None)
    return SignatureResolue(
        calculee, False, mail_html.texte_vers_html(calculee), None, mentions_cabinet
    )


def defaut(cle: str) -> ModeleResolu:
    """Le modèle du code pour cette clé, sans regarder la base."""
    return ModeleResolu(
        cle=cle,
        libelle=LIBELLES[cle],
        objet=DEFAUTS[cle]["objet"],
        corps=DEFAUTS[cle]["corps"],
        personnalise=False,
        maj_le=None,
    )


def _personnalises(
    session: SessionSql, utilisateur_id: uuid.UUID | None
) -> dict[str, TemplateMail]:
    if utilisateur_id is None:
        return {}
    return {
        ligne.cle: ligne
        for ligne in session.execute(
            sa.select(TemplateMail).where(
                TemplateMail.utilisateur_id == utilisateur_id
            )
        ).scalars()
    }


def _resolu(cle: str, ligne: TemplateMail | None) -> ModeleResolu:
    if ligne is None:
        return defaut(cle)
    return ModeleResolu(
        cle=cle,
        libelle=LIBELLES[cle],
        objet=ligne.objet,
        corps=ligne.corps,
        personnalise=True,
        maj_le=ligne.maj_le,
    )


def resoudre(
    session: SessionSql, utilisateur_id: uuid.UUID | None, cle: str
) -> ModeleResolu:
    """Le modèle EFFECTIF de ce CGP pour cette clé : le sien s'il l'a
    réécrit, sinon celui du code."""
    if utilisateur_id is None:
        return defaut(cle)
    ligne = session.execute(
        sa.select(TemplateMail).where(
            TemplateMail.utilisateur_id == utilisateur_id,
            TemplateMail.cle == cle,
        )
    ).scalar_one_or_none()
    return _resolu(cle, ligne)


def resoudre_tous(
    session: SessionSql, utilisateur_id: uuid.UUID
) -> list[ModeleResolu]:
    """Les six modèles effectifs, dans l'ordre du pipe : une requête, pas
    six. Les clés d'une ligne devenue inconnue (renommage d'étape) sont
    ignorées : le code fait foi sur la liste."""
    lignes = _personnalises(session, utilisateur_id)
    return [_resolu(cle, lignes.get(cle)) for cle in CLES]


def composer(
    session: SessionSql,
    utilisateur_id: uuid.UUID | None,
    cle: str,
    *,
    prenom: str | None,
    date_rdv: date,
    heure: time | None = None,
    lien_depot_url: str | None = None,
    nom_client: str = "",
) -> tuple[str, str]:
    """(sujet, corps) du mail `cle` composé POUR ce CGP : son modèle s'il
    l'a réécrit, sa signature si elle est libre, les défauts sinon.

    Seul chemin de composition de la file automatique. Le nom du CGP
    reste calculé (`Prénom NOM`) : il compose l'objet du mail, pas la
    signature, et n'est donc pas personnalisable."""
    utilisateur = (
        session.get(Utilisateur, utilisateur_id) if utilisateur_id else None
    )
    nom_cgp = nom_complet(utilisateur.prenom, utilisateur.nom) if utilisateur else ""
    modele = resoudre(session, utilisateur_id, cle)
    return rendre(
        {"objet": modele.objet, "corps": modele.corps},
        prenom,
        date_rdv,
        heure=heure,
        lien_depot_url=lien_depot_url,
        nom_client=nom_client,
        nom_cgp=nom_cgp,
        signature=signature_resolue(session, utilisateur).texte,
    )


def enregistrer(
    session: SessionSql,
    utilisateur_id: uuid.UUID,
    cle: str,
    objet: str,
    corps: str,
) -> ModeleResolu:
    """Pose ou remplace le modèle du CGP pour cette clé. Lève
    `VariablesInconnues` avant toute écriture."""
    verifier_variables(objet, corps)
    ligne = session.execute(
        sa.select(TemplateMail).where(
            TemplateMail.utilisateur_id == utilisateur_id,
            TemplateMail.cle == cle,
        )
    ).scalar_one_or_none()
    if ligne is None:
        ligne = TemplateMail(utilisateur_id=utilisateur_id, cle=cle)
        session.add(ligne)
    ligne.objet = objet
    ligne.corps = corps
    ligne.maj_le = datetime.now(tz=UTC)
    ligne.maj_par = utilisateur_id
    session.flush()
    return _resolu(cle, ligne)


def reinitialiser(
    session: SessionSql, utilisateur_id: uuid.UUID, cle: str
) -> ModeleResolu:
    """Efface le modèle du CGP : la clé retombe sur le texte du code.
    Idempotent (rien à effacer = déjà par défaut)."""
    session.execute(
        sa.delete(TemplateMail).where(
            TemplateMail.utilisateur_id == utilisateur_id,
            TemplateMail.cle == cle,
        )
    )
    return defaut(cle)
