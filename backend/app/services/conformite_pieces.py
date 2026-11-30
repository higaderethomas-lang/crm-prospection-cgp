"""Conformité d'une pièce déposée : les règles.

Une pièce déposée se LIT (`services/lecture_pieces`) et se VÉRIFIE : une
carte d'identité périmée et un justificatif au nom d'un tiers ne doivent pas
entrer au dossier sans que rien ne le dise.

**Un CODE stable par règle, le texte n'est que de l'affichage.** Une alerte
qui s'écarte par comparaison de son TEXTE EXACT ressusciterait toutes les
alertes déjà écartées au premier libellé reformulé. Ici, `Verdict.code` est
l'identité de la règle : il vit en base, il s'écarte, il se compte.
`texte_cgp` et `texte_client` se réécrivent librement.

**Deux destinataires, deux textes.** `texte_cgp` est ce que lit le
conseiller. `texte_client` est la phrase adressée au CLIENT, à la deuxième
personne, actionnable telle quelle, et elle vaut None quand il n'y a rien
à redemander. Une alerte ne part au client QUE si elle appelle une PIÈCE.
Une DIVERGENCE de données (prénom, date de naissance, adresse) ne part
JAMAIS : le conseiller tranche, on ne fait pas arbitrer le client. La nature
est attachée là où le verdict est PRODUIT, jamais devinée par analyse du
texte affiché.

**Ne jamais conclure sur une lecture absente.** Pas de lecture (photo, PDF
scanné, MRZ dont une clé tombe faux), pas de verdict sur le contenu : le
silence de ce module ne vaut pas « pièce conforme », et il se dit
(`controle_sans_conclusion`). Deux exceptions, et ce sont des FAITS et non
des lectures : `date_illisible` (la lecture a abouti, le champ attendu
manque) et `cni_face_manquante`, qui ne lit rien et compte des faces. C'est
justement ce qui lui permet de parler sur la photo qu'aucun lecteur local
n'ouvre.

Les RÈGLES sont pures : elles se testent sans Postgres ni réseau. Trois
fonctions seulement touchent la base, toutes en bas de fichier :
`analyser_et_controler`, `faces_identite_au_dossier` (le dossier ne se
juge pas sur le seul fichier qui arrive) et `oublier_faces_manquantes`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Literal

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.services.horloge import aujourdhui_paris
from app.services.lecture_pieces import (
    TYPE_DOMICILE,
    TYPE_IDENTITE,
    LecturePiece,
    compter_faces,
    lecture_en_json,
    lire_piece,
)
from app.services.normalisation_identite import (
    meme_nom,
    memes_personnes,
    tokens_nom,
)
from app.services.rapports import formats
from app.services.texte.fausses_contradictions import villes_equivalentes

__all__ = [
    "CODE_FACE_MANQUANTE",
    "CODE_SANS_CONCLUSION",
    "TEXTE_SANS_CONCLUSION",
    "Verdict",
    "analyser_et_controler",
    "avis_tient_lieu_de_domicile",
    "compter_faces",
    "controler",
    "est_piece_identite",
    "faces_identite_au_dossier",
    "identite_a_renouveler",
    "lire_piece",
    "oublier_faces_manquantes",
    "seuil_justificatif_jours",
    "verdicts_par_piece",
]

Gravite = Literal["bloquant", "avertissement", "information"]

# Une pièce d'identité qui expire dans moins de six mois n'est pas un
# problème du client : sa pièce est ENCORE valable, il n'a aucun nouveau
# titre à transmettre. C'est une échéance que le cabinet anticipe, d'où
# une information sans texte client.
SEUIL_EXPIRATION_PROCHE_JOURS = 180

# Un justificatif de domicile de plus de trois mois n'est pas recevable en
# entrée en relation.
SEUIL_JUSTIFICATIF_JOURS = 90

# DEUX SEUILS, PAS UN. Trois mois est la règle d'un justificatif COURANT
# (facture, quittance) : le client en produit un neuf à tout moment. Une
# pièce ANNUELLE n'en produit qu'un par an : lui opposer trois mois, c'est la
# refuser onze mois sur douze alors que le client a déposé la dernière qui
# existe. Nature inconnue ou non lue : le seuil courant, le plus strict.
SEUIL_JUSTIFICATIF_ANNUEL_JOURS = 365
NATURES_JUSTIFICATIF_ANNUELLES = frozenset({"attestation_assurance_habitation", "echeancier"})


def seuil_justificatif_jours(nature: str | None) -> int:
    """L'âge maximal admis d'un justificatif de domicile de cette nature lue
    (`LecturePiece.nature`), en jours."""
    if (nature or "").casefold() in NATURES_JUSTIFICATIF_ANNUELLES:
        return SEUIL_JUSTIFICATIF_ANNUEL_JOURS
    return SEUIL_JUSTIFICATIF_JOURS


def _date_lue(lecture: dict | None, cle: str) -> date | None:
    """Une date ISO de `piece_dossier.lecture_json`, ou None."""
    brut = (lecture or {}).get(cle) if isinstance(lecture, dict) else None
    try:
        return date.fromisoformat(str(brut)[:10]) if brut else None
    except ValueError:
        return None


def avis_tient_lieu_de_domicile(
    lecture: dict | None, code_postal_fiche: str | None, nature_personne: str | None, jour: date
) -> bool:
    """L'avis d'imposition lu vaut-il justificatif de domicile ?

    L'avis est une pièce annuelle reçue partout comme justificatif ; le
    redemander à un client qui vient de le déposer à la bonne adresse, c'est
    lui faire chercher une facture pour rien. Trois conditions : l'avis est
    de l'année (émis il y a un an au plus, `SEUIL_JUSTIFICATIF_ANNUEL_JOURS`),
    son code postal lu est celui de la fiche, et la personne n'est pas une
    société (le Kbis y pourvoit).

    Limite connue : le code postal seul, pas la voie. Plafond : un
    déménagement dans la même commune passe. Évolution possible :
    `normalisation_identite` sur la voie si le cas remonte. Un avis sans code
    postal ni date lus (lecture partielle) ne tient lieu de rien."""
    if nature_personne == "morale":
        return False
    cp_fiche = (code_postal_fiche or "").strip()
    cp_avis = str((lecture or {}).get("code_postal") or "").strip() if isinstance(lecture, dict) else ""
    emis = _date_lue(lecture, "date_document")
    if not cp_fiche or cp_avis != cp_fiche or emis is None:
        return False
    return 0 <= (jour - emis).days <= SEUIL_JUSTIFICATIF_ANNUEL_JOURS


# UNE PIÈCE D'IDENTITÉ QUI EXPIRE SE REDEMANDE AVANT : sans cela, le client
# établi découvrirait sa pièce expirée à la signature suivante. À trente
# jours, la pièce redevient attendue au portail ; l'information à six mois
# (`cni_expire_bientot`) reste celle du conseiller.
SEUIL_RENOUVELLEMENT_IDENTITE_JOURS = 30


def identite_a_renouveler(lecture: dict | None, jour: date) -> bool:
    """La pièce d'identité lue expire-t-elle dans 30 jours ou moins (ou
    a-t-elle déjà expiré) ? Seule une expiration LUE compte : la bande MRZ de
    la CNI de 1995 ne la porte pas (validité prorogée de 10 à 15 ans selon des
    critères qu'elle ne dit pas, `lecture_pieces/mrz._lire_cni_1995`), et une
    pièce non lue ne s'invente pas d'échéance."""
    expiration = _date_lue(lecture, "date_expiration")
    return expiration is not None and (expiration - jour).days <= SEUIL_RENOUVELLEMENT_IDENTITE_JOURS


# Une carte d'identité (comme un titre de séjour) porte son état civil d'un
# côté et sa MRZ de l'autre : il en faut DEUX faces, c'est ce que le libellé
# client réclame (« carte d'identité (recto-verso) ou passeport »). Un
# passeport, lui, se suffit de sa page photo.
FACES_CARTE_IDENTITE = 2

# Code de la règle, stable comme tous les autres : c'est lui qui s'écarte, se
# compte et se relit en base, jamais le texte.
CODE_FACE_MANQUANTE = "cni_face_manquante"

# CE QUE LE CONSEILLER LIT QUAND RIEN N'A PU ÊTRE VÉRIFIÉ. Une pièce sans
# verdict s'affiche « Contrôlée le ... : rien à signaler. », phrase vraie d'un
# document lu et conforme comme d'un fichier qu'on n'a pas su ouvrir : une
# ABSTENTION se lirait comme un quitus.
#
# `information` et non `avertissement` : rien n'est demandé au conseiller,
# on lui dit seulement que le contrôle n'a rien pu conclure. Une photo de
# justificatif sans couche texte est le cas ORDINAIRE, en faire un « à
# vérifier » noierait les vrais.
#
# Aucun `texte_client` : le client final n'a rien à faire de cette phrase,
# sa pièce est bien arrivée (un verdict sans texte client ne sort pas du
# portail).
#
# Rendu par `controler`, il vaut pour les deux chemins de dépôt (portail et
# conseiller) : c'est la fonction qui SAIT qu'elle s'abstient.
# `controle_depot` réexporte les deux noms.
CODE_SANS_CONCLUSION = "controle_sans_conclusion"
# « Type non reconnu » avant « illisible » : la lecture s'abstient aussi sur
# un document parfaitement lisible dont elle ne sait pas le type (un DER
# signé, un contrat), et dire « illisible » serait faux.
TEXTE_SANS_CONCLUSION = (
    "Contrôle sans conclusion : type de document non reconnu, ou document "
    "illisible ; rien n'y a été vérifié."
)

# Types déclarés qui ne prétendent rien : les confronter à la lecture
# produirait un `type_inattendu` à chaque pièce non typée.
_TYPES_MUETS = frozenset({"autre", ""})

_LIBELLES_TYPE = {
    TYPE_IDENTITE: "pièce d'identité",
    TYPE_DOMICILE: "justificatif de domicile",
    "rib": "RIB",
    "avis_imposition": "avis d'imposition",
}


@dataclass(frozen=True)
class Verdict:
    """Un point de contrôle rendu sur une pièce.

    `code` : l'identité stable de la règle, la seule chose sur quoi
    s'appuyer en base, dans un filtre ou dans un compte.
    `gravite` : « bloquant » refuse la pièce, « avertissement » appelle
    l'arbitrage du CGP, « information » ne demande rien.
    `texte_cgp` : ce que lit le conseiller.
    `texte_client` : la phrase adressée au client, ou None quand rien ne se
    redemande.
    `champ` : le champ de la fiche que le CGP doit trancher pour éteindre
    le verdict, quand il y en a un. Sans lui, une divergence s'affiche sans
    que rien ne soit cliquable et le verdict ne peut plus tomber.
    """

    code: str
    gravite: Gravite
    texte_cgp: str
    texte_client: str | None = None
    champ: str | None = None


def _jour(valeur: date) -> str:
    """Une date lue par un humain se lit « 14/02/2024 », pas « 2024-02-14 »."""
    return formats.date_courte(valeur)


def _libelle(type_piece: str | None) -> str:
    return _LIBELLES_TYPE.get(type_piece or "", "pièce")


def _type_declare(piece: Any) -> str | None:
    """Le type annoncé au dépôt : l'id fin du référentiel, sinon l'enum CGP."""
    declare = getattr(piece, "type_piece", None) or getattr(piece, "type", None)
    return None if (declare or "") in _TYPES_MUETS else declare


def _nom_lu(lecture: LecturePiece) -> str | None:
    """Le nom porté par la pièce, quel que soit son genre de pièce."""
    if lecture.type_lu == TYPE_IDENTITE:
        return " ".join(x for x in (lecture.nom, lecture.prenoms) if x) or None
    return lecture.titulaire


def _tokens_personne(personne: Any) -> set[str]:
    return tokens_nom(getattr(personne, "nom", None)) | tokens_nom(
        getattr(personne, "prenom", None)
    )


def _classer_si_non_typee(piece: Any, lecture: LecturePiece | None) -> None:
    """Le type LU classe une pièce que PERSONNE n'a typée.

    « attestation de domicile.pdf » arrive au portail sans que le client
    précise quoi que ce soit. Rien ne la range, la fiche ne peut que
    l'afficher sous son nom de fichier et le portail continue de réclamer un
    justificatif de domicile qui est pourtant là. Quand la lecture conclut
    et que rien n'a été déclaré, le type lu devient le type de la pièce :
    elle se classe seule.

    « Rien n'a été déclaré » se lit sur `_type_declare` et pas sur le seul
    `type_piece` : un CGP qui a choisi « Pièce d'identité » dans l'enum de
    la pièce a déclaré quelque chose, même si le type fin reste nul.

    **Un type déclaré ne s'écrase JAMAIS**, même quand la lecture dit
    autre chose. Le verdict `type_inattendu` existe exactement pour ce cas
    et c'est le CGP qui tranche : la lecture d'un justificatif se fait par
    ancres imprimées, elle se trompe, et reclasser en silence contre ce
    qui a été annoncé effacerait l'écart au lieu de le montrer.
    """
    if lecture is None or _type_declare(piece) is not None:
        return
    # Seule une lecture SÛRE classe : le bloc d'adresse seul garde la pièce
    # « Sans précision », le CGP la nomme.
    if lecture.certitude != "sure":
        return
    piece.type_piece = lecture.type_lu


# ---------------------------------------------------------------------------
# Les règles
# ---------------------------------------------------------------------------


def est_piece_identite(piece: Any, lecture: LecturePiece | None) -> bool:
    """Cette pièce est-elle une pièce d'identité ?

    La LECTURE tranche quand elle conclut, la déclaration sinon : une
    facture déposée dans la case « Pièce d'identité » n'est pas une pièce
    d'identité (elle a déjà son `type_inattendu`), et une CNI déposée sans
    rien préciser en est une.
    """
    if lecture is not None:
        return lecture.type_lu == TYPE_IDENTITE
    return _type_declare(piece) == TYPE_IDENTITE


def _face_manquante(lecture: LecturePiece | None, faces: int | None) -> list[Verdict]:
    """Une carte d'identité déposée à moitié.

    Un recto envoyé sans le verso, sans aucun message d'erreur : le dossier
    passerait pour complet et le conseiller le découvrirait au moment de
    souscrire.

    AVERTISSEMENT ET NON BLOCAGE, pour deux raisons qui vont dans le même
    sens. Un recto seul n'est pas une pièce FAUSSE, c'est une pièce
    INCOMPLÈTE : le refuser ferait tout recommencer au client alors que sa
    première face est bonne. Et surtout, cette règle ne repose sur AUCUNE
    lecture sûre du contenu : une photo de passeport n'est pas lisible en
    local, elle se compte comme une face de carte. La doctrine de prudence
    (« on ne refuse QUE sur une lecture SÛRE ») interdit donc de fermer la
    porte ici, et le texte client assume l'incertitude en nommant les deux
    cas.

    `faces` nul (fichier illisible, pièce qui n'est pas une pièce
    d'identité) : on ne conclut pas, comme partout ici.
    """
    if faces is None or faces >= FACES_CARTE_IDENTITE:
        return []
    if lecture is not None and lecture.type_document == "passeport":
        # Lu comme un passeport (MRZ TD3, clés vérifiées) : sa page photo
        # porte tout, il n'y a pas de seconde face à réclamer.
        return []
    return [
        Verdict(
            code=CODE_FACE_MANQUANTE,
            gravite="avertissement",
            texte_cgp=(
                "Une seule face reçue pour la pièce d'identité : le recto ou "
                "le verso manque (sauf passeport)."
            ),
            texte_client=(
                "Nous n'avons reçu qu'une seule face de votre pièce "
                "d'identité : s'il s'agit d'une carte d'identité, déposez "
                "aussi l'autre face. Un passeport se dépose en une seule "
                "page."
            ),
        )
    ]


def _type_inattendu(piece: Any, lecture: LecturePiece) -> list[Verdict]:
    """La pièce ne se lit pas comme ce qu'elle prétend être.

    Avertissement et non blocage : la lecture ne reconnaît qu'une partie du
    référentiel, et une pièce déposée dans la mauvaise case reste une pièce
    valable. Le CGP la reclasse.
    """
    declare = _type_declare(piece)
    if declare is None or declare == lecture.type_lu or lecture.certitude != "sure":
        return []
    return [
        Verdict(
            code="type_inattendu",
            gravite="avertissement",
            texte_cgp=(
                f"Déposée en « {_libelle(declare)} », cette pièce se lit comme "
                f"une {_libelle(lecture.type_lu)}."
            ),
        )
    ]


def _piece_tiers(lecture: LecturePiece, personne: Any) -> list[Verdict]:
    """La pièce est au nom de quelqu'un d'autre.

    Règle de rapprochement volontairement LARGE (un token de nom partagé
    suffit, cf. `normalisation_identite.memes_personnes`) : le verdict est
    bloquant, un faux positif renverrait un vrai client déposer une pièce
    qu'il a déjà. Les écarts plus fins ressortent en `identite_divergente`.

    Rien si l'un des deux côtés est inconnu : on ne conclut pas sur une
    identité qu'on n'a pas.
    """
    nom_lu = _nom_lu(lecture)
    if not nom_lu or not _tokens_personne(personne):
        return []
    connu = " ".join(
        x for x in (getattr(personne, "prenom", None), getattr(personne, "nom", None)) if x
    )
    if memes_personnes(nom_lu, connu):
        return []

    if lecture.type_lu == TYPE_IDENTITE:
        # « ... ou une attestation d'hébergement » est écrit pour le
        # justificatif de domicile : la proposer à qui a déposé la carte
        # d'identité de son conjoint n'a aucun sens. Même code, texte adapté
        # au support.
        client = (
            f"Cette pièce d'identité est au nom de {nom_lu} : déposez votre "
            "propre pièce d'identité."
        )
    else:
        client = (
            f"Ce document est au nom de {nom_lu} : déposez un document à votre "
            "nom, ou une attestation d'hébergement."
        )
    return [
        Verdict(
            code="piece_tiers",
            gravite="bloquant",
            texte_cgp=(
                f"{_libelle(lecture.type_lu).capitalize()} au nom de « {nom_lu} », "
                f"hors dossier de {connu}."
            ),
            texte_client=client,
            champ="nom",
        )
    ]


def _validite_identite(
    lecture: LecturePiece, aujourdhui: date, face_manquante: bool = False
) -> list[Verdict]:
    """Péremption d'une pièce d'identité.

    `face_manquante` tait le seul avertissement « date non lue » : il manque
    une face, c'est la RAISON, et la dire deux fois de deux façons fait
    chercher deux problèmes là où il y en a un (une carte reconnue à son
    titre sans bande lisible sortirait les deux). La péremption, elle, ne se
    tait jamais : une date LUE et dépassée est un fait, quel que soit le
    nombre de faces reçues.
    """
    if lecture.date_expiration is None:
        if face_manquante:
            return []
        return [
            Verdict(
                code="date_illisible",
                gravite="avertissement",
                texte_cgp=(
                    "Date d'expiration non lue sur la pièce d'identité : à "
                    "vérifier sur le document."
                ),
                champ="date_expiration",
            )
        ]
    if lecture.date_expiration < aujourdhui:
        return [
            Verdict(
                code="cni_expiree",
                gravite="bloquant",
                texte_cgp=(
                    f"Pièce d'identité expirée depuis le "
                    f"{_jour(lecture.date_expiration)}."
                ),
                texte_client=(
                    f"Votre pièce d'identité a expiré le "
                    f"{_jour(lecture.date_expiration)} : déposez une pièce en "
                    "cours de validité."
                ),
                champ="date_expiration",
            )
        ]
    if (lecture.date_expiration - aujourdhui).days < SEUIL_EXPIRATION_PROCHE_JOURS:
        # Aucun texte client : la pièce est ENCORE valable, le client n'a
        # rien de neuf à transmettre. Échéance à anticiper côté cabinet.
        return [
            Verdict(
                code="cni_expire_bientot",
                gravite="information",
                texte_cgp=(
                    f"Pièce d'identité valable jusqu'au "
                    f"{_jour(lecture.date_expiration)} (moins de 6 mois)."
                ),
                champ="date_expiration",
            )
        ]
    return []


def _identite_divergente(lecture: LecturePiece, personne: Any) -> list[Verdict]:
    """État civil de la pièce contre celui de la fiche.

    Jamais redemandé au client : la pièce est là, c'est au CGP de choisir
    la valeur qui fait foi. Un verdict par champ en cause, avec son `champ` :
    c'est ce qui rend l'écart arbitrable là où il se lit.

    Le NOM est comparé lui aussi : la MRZ porte le nom de NAISSANCE, la fiche
    porte souvent un nom d'usage marital. L'écart est réel et c'est au CGP de
    le trancher ; le taire laisserait passer la seule divergence d'état civil
    qui ne déclenche pas `piece_tiers`.
    """
    verdicts: list[Verdict] = []
    for champ, lu, connu in (
        ("nom", lecture.nom, getattr(personne, "nom", None)),
        ("prenom", lecture.prenoms, getattr(personne, "prenom", None)),
    ):
        if not lu or not connu:
            continue
        # LE NOM PAR LA RÈGLE DE `meme_nom` : un mot partagé tairait
        # « SILVA » contre « DA SILVA », deux noms ; la mention
        # (« MARTIN EPSE DURAND » contre « DURAND ») ne diverge pas.
        if champ == "nom" and meme_nom(lu, connu):
            continue
        # Intersection et non égalité : « JULIEN » ne diverge pas de
        # « Julien Pierre », un prénom d'usage n'est pas un désaccord.
        if champ == "prenom" and tokens_nom(lu) & tokens_nom(connu):
            continue
        verdicts.append(
            Verdict(
                code="identite_divergente",
                gravite="avertissement",
                texte_cgp=(
                    f"{'Nom' if champ == 'nom' else 'Prénom'} sur la pièce : "
                    f"« {lu} » ; sur la fiche : « {connu} »."
                ),
                champ=champ,
            )
        )

    naissance = getattr(personne, "date_naissance", None)
    if lecture.date_naissance and naissance and lecture.date_naissance != naissance:
        verdicts.append(
            Verdict(
                code="identite_divergente",
                gravite="avertissement",
                texte_cgp=(
                    f"Date de naissance sur la pièce : "
                    f"{_jour(lecture.date_naissance)} ; sur la fiche : "
                    f"{_jour(naissance)}."
                ),
                champ="date_naissance",
            )
        )
    return verdicts


def _fraicheur_justificatif(lecture: LecturePiece, aujourdhui: date) -> list[Verdict]:
    """Un justificatif de domicile trop ancien n'est pas recevable : trois
    mois, un an pour une pièce annuelle (`seuil_justificatif_jours`)."""
    if lecture.date_document is None:
        return [
            Verdict(
                code="date_illisible",
                gravite="avertissement",
                texte_cgp=(
                    "Date d'émission non lue sur le justificatif de domicile : "
                    "à vérifier sur le document."
                ),
                champ="date_document",
            )
        ]
    seuil = seuil_justificatif_jours(lecture.nature)
    if (aujourdhui - lecture.date_document).days > seuil:
        duree = "d'un an" if seuil == SEUIL_JUSTIFICATIF_ANNUEL_JOURS else "de 3 mois"
        return [
            Verdict(
                code="justificatif_trop_vieux",
                gravite="bloquant",
                texte_cgp=(
                    f"Justificatif de domicile du {_jour(lecture.date_document)} : "
                    f"plus {duree}."
                ),
                texte_client=(
                    f"Ce justificatif de domicile date du "
                    f"{_jour(lecture.date_document)} : il en faut un de moins "
                    f"{duree}."
                ),
                champ="date_document",
            )
        ]
    return []


def _adresse_divergente(lecture: LecturePiece, personne: Any) -> list[Verdict]:
    """L'adresse du justificatif contre celle de la fiche.

    Comparaison sur le code postal puis la ville, et DÉLIBÉRÉMENT PAS sur
    la rue : elle serait fausse plus souvent que juste. « 12 rue de la
    Bourse », « 12 r. de la Bourse » et « 12, rue de la Bourse » sont la même
    adresse et trois chaînes différentes ; un avertissement sur ce bruit
    apprendrait au conseiller à ne plus les lire, ce qui coûterait les vrais.
    Le code postal prime : il départage deux communes homonymes et se lit
    sans ambiguïté.

    Avertissement, jamais un texte client : un déménagement est légitime et
    c'est la fiche qui est à jour, pas la pièce à redemander.
    """
    cp_lu, cp_connu = lecture.code_postal, getattr(personne, "code_postal", None)
    if cp_lu and cp_connu and cp_lu.strip() != cp_connu.strip():
        return [
            Verdict(
                code="adresse_divergente",
                gravite="avertissement",
                texte_cgp=(
                    f"Code postal du justificatif : {cp_lu} ; sur la fiche : "
                    f"{cp_connu.strip()}."
                ),
                champ="code_postal",
            )
        ]
    # La même commune écrite autrement n'est pas un écart
    # (`texte/fausses_contradictions.villes_equivalentes`) : « ST GERMAIN EN
    # LAYE », « PARIS 15E ARRONDISSEMENT », « LYON CEDEX 03 » contre la ville
    # de la fiche.
    ville_lue, ville_connue = lecture.ville, getattr(personne, "ville", None)
    if ville_lue and ville_connue and not villes_equivalentes(ville_lue, ville_connue):
        return [
            Verdict(
                code="adresse_divergente",
                gravite="avertissement",
                texte_cgp=(
                    f"Ville du justificatif : {ville_lue} ; sur la fiche : "
                    f"{ville_connue}."
                ),
                champ="ville",
            )
        ]
    return []


def controler(
    piece: Any,
    lecture: LecturePiece | None,
    personne: Any,
    aujourdhui: date,
    faces_identite: int | None = None,
) -> list[Verdict]:
    """Tous les verdicts d'une pièce, dans l'ordre de gravité décroissante.

    Fonction PURE : ni base, ni réseau, ni horloge implicite. `aujourdhui`
    est un paramètre pour que la péremption se teste à la journée près, et
    `faces_identite` (le nombre de faces de pièce d'identité que porte le
    dossier, celle-ci comprise) parce que la question ne se tranche pas sur
    un seul fichier : il se compte en base, chez l'appelant
    (`faces_identite_au_dossier`). Nul = on ne l'a pas compté, donc on ne
    conclut pas.

    Sans lecture, aucun verdict SUR LE CONTENU : le silence de cette
    fonction ne vaut pas « pièce conforme », il vaut « rien n'a pu être
    vérifié ». Le compte des faces échappe à cette règle et c'est voulu :
    il ne lit rien, il compte des fichiers et des pages. Même statut que
    `date_illisible`, qui est un fait et non une lecture.
    """
    verdicts = _face_manquante(lecture, faces_identite)
    if lecture is None:
        # L'abstention se DIT : sans elle, ce retour muet s'affiche « rien à
        # signaler » sur la fiche du conseiller. Rien n'est ajouté dès qu'un
        # verdict existe : la pièce dit alors déjà quelque chose, et
        # l'abstention porterait sur ce qui n'a pas été lu, pas sur la pièce.
        return verdicts or [
            Verdict(
                code=CODE_SANS_CONCLUSION,
                gravite="information",
                texte_cgp=TEXTE_SANS_CONCLUSION,
            )
        ]

    verdicts += _type_inattendu(piece, lecture)
    # Une lecture PROBABLE ne juge pas la pièce comme ce qu'elle suggère : un
    # RIB lu par son bloc d'adresse n'est ni un justificatif périmé, ni la
    # pièce d'un tiers, ni une adresse qui diverge.
    if lecture.certitude != "sure":
        return verdicts or [
            Verdict(
                code=CODE_SANS_CONCLUSION,
                gravite="information",
                texte_cgp=TEXTE_SANS_CONCLUSION,
            )
        ]
    tiers = _piece_tiers(lecture, personne)
    verdicts += tiers

    if lecture.type_lu == TYPE_IDENTITE:
        verdicts += _validite_identite(
            lecture,
            aujourdhui,
            face_manquante=any(v.code == CODE_FACE_MANQUANTE for v in verdicts),
        )
        if not tiers:
            # Une pièce d'un TIERS diverge de la fiche par construction :
            # doubler le verdict bloquant d'avertissements d'état civil
            # noierait le seul message utile (« ce n'est pas sa pièce »).
            verdicts += _identite_divergente(lecture, personne)
    elif lecture.type_lu == TYPE_DOMICILE:
        verdicts += _fraicheur_justificatif(lecture, aujourdhui)
        verdicts += _adresse_divergente(lecture, personne)

    ordre = {"bloquant": 0, "avertissement": 1, "information": 2}
    return sorted(verdicts, key=lambda v: ordre[v.gravite])


# ---------------------------------------------------------------------------
# Application : lire, contrôler, persister
# ---------------------------------------------------------------------------


def faces_identite_au_dossier(
    session: SessionSql, piece: PieceDossier, lecture: LecturePiece | None,
    contenu: bytes,
) -> int | None:
    """Combien de faces de pièce d'identité le dossier porte, `piece` comprise.

    Deux sources, parce qu'une carte arrive des deux façons : les PAGES du
    fichier qu'on tient (un scan recto-verso est un PDF de deux pages) et
    les AUTRES pièces d'identité déjà au dossier (le client photographie
    chaque côté et dépose deux fichiers).

    Les autres pièces comptent pour UNE face chacune, sans rouvrir leur
    contenu : leur fichier devrait être relu à chaque dépôt pour en compter
    les pages, et la question posée ici est seulement « atteint-on deux
    faces ? ». Un minorant y suffit, et il ne peut que faire parler la règle
    trop peu, jamais trop.

    None quand la question ne se pose pas (ce n'est pas une pièce
    d'identité) ou qu'on ne sait pas compter (fichier illisible).
    """
    if not est_piece_identite(piece, lecture):
        return None
    faces = compter_faces(contenu, piece.mime)
    if faces is None:
        return None
    autres = session.execute(
        sa.select(sa.func.count(PieceDossier.id)).where(
            PieceDossier.personne_id == piece.personne_id,
            PieceDossier.id != piece.id,
            PieceDossier.supprime_le.is_(None),
            # Même lecture du type que `_type_declare` (l'id fin, l'enum
            # CGP en repli), écrite en deux branches et non en COALESCE :
            # `type` est un type énuméré Postgres, il ne se mélange pas au
            # texte de `type_piece`.
            sa.or_(
                PieceDossier.type_piece == TYPE_IDENTITE,
                sa.and_(
                    PieceDossier.type_piece.is_(None),
                    PieceDossier.type == TYPE_IDENTITE,
                ),
            ),
        )
    ).scalar_one()
    return faces + autres


def oublier_faces_manquantes(session: SessionSql, personne_id: uuid.UUID) -> None:
    """Efface le verdict `cni_face_manquante` de TOUT le dossier.

    Ce verdict ne dit rien du fichier sur lequel il est posé : il dit que
    le DOSSIER n'a qu'une face de pièce d'identité. Dès qu'une seconde
    arrive, il est faux partout, y compris sur la pièce déposée en
    premier, que personne ne redéposera pour le faire tomber. Sans cet
    effacement, le client corrige et continue de lire qu'il lui manque une
    face : le défaut deviendrait impossible à corriger.
    """
    pieces = set(
        session.execute(
            sa.delete(VerdictPiece)
            .where(
                VerdictPiece.personne_id == personne_id,
                VerdictPiece.code == CODE_FACE_MANQUANTE,
            )
            .returning(VerdictPiece.piece_id)
        ).scalars()
    )
    # UNE PIÈCE QUI NE S'EST PAS LAISSÉ LIRE GARDE SON ABSTENTION. Sur une
    # photo illisible, ce verdict tenait lieu de « contrôle sans conclusion »
    # (`controler` n'ajoute rien quand un verdict existe) ; effacé, la pièce
    # resterait analysée et sans verdict, et l'écran la dirait « contrôlée :
    # aucune anomalie détectée ». Un permis de conduire déposé en pièce
    # d'identité s'afficherait ainsi conforme.
    if pieces:
        avec_verdict = set(
            session.execute(
                sa.select(VerdictPiece.piece_id).where(
                    VerdictPiece.piece_id.in_(pieces)
                )
            ).scalars()
        )
        for piece in session.execute(
            sa.select(PieceDossier).where(
                PieceDossier.id.in_(pieces - avec_verdict),
                PieceDossier.supprime_le.is_(None),
                # JSONB : une lecture absente s'y range en `null` JSON,
                # pas en NULL SQL ; les deux disent « jamais lue ».
                sa.func.coalesce(
                    sa.func.jsonb_typeof(PieceDossier.lecture_json), "null"
                ) == "null",
            )
        ).scalars():
            session.add(
                VerdictPiece(
                    piece_id=piece.id,
                    personne_id=piece.personne_id,
                    code=CODE_SANS_CONCLUSION,
                    gravite="information",
                    texte_cgp=TEXTE_SANS_CONCLUSION,
                )
            )


def analyser_et_controler(
    session: SessionSql, piece: PieceDossier, contenu: bytes
) -> list[Verdict]:
    """Lecture déterministe de la pièce, verdicts, persistance idempotente.

    Les verdicts de la pièce sont REMPLACÉS, jamais accumulés : ils sont un
    ÉTAT recalculable, pas un journal. Rejouer l'analyse sur la même pièce
    au même jour rend exactement la même chose en base : c'est ce qui
    autorise le dépôt à rappeler cette fonction à chaque fois sans empiler
    de doublons.

    `piece.lecture_json` garde ce qui a été lu (audit : sur quoi le verdict
    s'appuie-t-il ?) et `piece.analyse_le` quand. Une lecture qui n'aboutit
    pas remet `lecture_json` à nul : la colonne dit l'état COURANT, pas
    l'historique des tentatives.
    """
    aujourdhui = aujourdhui_paris()
    personne = session.get(Personne, piece.personne_id)
    lecture = lire_piece(
        contenu, piece.mime, piece.type_piece or piece.type, aujourdhui
    )
    faces = faces_identite_au_dossier(session, piece, lecture, contenu)
    verdicts = controler(piece, lecture, personne, aujourdhui, faces)

    if faces is not None and faces >= FACES_CARTE_IDENTITE:
        # La seconde face vient d'arriver : l'avertissement posé sur la
        # première n'a plus lieu d'être, et elle ne repassera pas ici.
        oublier_faces_manquantes(session, piece.personne_id)
    session.execute(
        sa.delete(VerdictPiece).where(VerdictPiece.piece_id == piece.id)
    )
    for verdict in verdicts:
        session.add(
            VerdictPiece(
                piece_id=piece.id,
                personne_id=piece.personne_id,
                code=verdict.code,
                gravite=verdict.gravite,
                texte_cgp=verdict.texte_cgp,
                texte_client=verdict.texte_client,
                champ=verdict.champ,
            )
        )
    piece.lecture_json = lecture_en_json(lecture)
    piece.analyse_le = datetime.now(timezone.utc)
    # APRÈS les verdicts : ceux-ci se rendent sur ce qui a été DÉCLARÉ, le
    # classement est ce qu'on en tire ensuite. L'ordre inverse ne changerait
    # rien aujourd'hui (`_type_inattendu` se tait sans déclaration), il
    # ferait juste dépendre les règles d'une écriture qui les précède.
    _classer_si_non_typee(piece, lecture)
    session.flush()
    return verdicts


def verdicts_par_piece(
    session: SessionSql, piece_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[VerdictPiece]]:
    """Les verdicts des pièces données, groupés, en UNE requête.

    Jamais une requête par pièce : la fiche en liste une quinzaine. Ordre de
    gravité décroissante, stable d'un appel à l'autre.
    """
    if not piece_ids:
        return {}
    lignes = session.execute(
        sa.select(VerdictPiece)
        .where(VerdictPiece.piece_id.in_(piece_ids))
        .order_by(VerdictPiece.piece_id, VerdictPiece.calcule_le, VerdictPiece.id)
    ).scalars()
    ordre = {"bloquant": 0, "avertissement": 1, "information": 2}
    groupes: dict[uuid.UUID, list[VerdictPiece]] = {}
    for ligne in lignes:
        groupes.setdefault(ligne.piece_id, []).append(ligne)
    for verdicts in groupes.values():
        verdicts.sort(key=lambda v: ordre.get(v.gravite, 9))
    return groupes
