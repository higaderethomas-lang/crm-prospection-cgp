"""Doublons de personnes : la même personne saisie deux fois.

Sans ce contrôle, une ligne recopiée deux fois dans le fichier d'import
entrerait deux fois, et un lead d'une conseillère, réimporté par son
titulaire avec le même téléphone et le même email, deviendrait une seconde
fiche chez un autre conseiller du cabinet : deux conseillers appelleraient
la même personne. Même chose à la saisie manuelle d'un prospect déjà lead.

TROIS CLÉS, dans cet ordre de force :

- l'email, rogné et en minuscules ;
- le téléphone, réduit à ses NEUF derniers chiffres : « 06 12 34 56 78 »,
  « 0612345678 » et « +33 6 12 34 56 78 » sont le même numéro, et neuf
  chiffres sont ce qu'un numéro français garde une fois l'indicatif ôté. Un
  numéro de moins de neuf chiffres ne sert pas de clé : « 12 » n'identifie
  personne ;
- le nom ET le prénom, sans casse, sans accents ni ponctuation
  (« Jean-Pierre » = « jean pierre »). Jamais le nom seul : deux MARTIN ne
  sont pas une personne, et un prénom absent ne fait donc jamais clé.

LE NOM SE COMPARE PAR RÈGLE, et non à l'égalité de la forme pliée
(`meme_personne_par_le_nom`). Deux défauts ainsi fermés : « Rose » contre
« Rose-Marie » manqué (doublon ouvert), et deux homonymes nés à des dates
différentes déclarés doublons et retirés EN SILENCE de l'import. Une date
de naissance ou un e-mail présents des deux côtés et
différents séparent deux homonymes ; le nom écrit avec sa mention
(« GUILLOT EPSE DOUCET ») reste le nom d'usage (« DOUCET ») ; la particule fait
partie du nom (« GALL » n'est pas « LE GALL »).

Le PÉRIMÈTRE est celui du demandeur (`restreindre_au_perimetre`) : on ne
signale que ce qu'il peut voir, et une fiche hors de son périmètre n'a pas à
se révéler par un refus. Tous statuts (lead, prospect, client), archivés
compris : un « pas intéressé » réimporté est précisément le contact qu'on ne
veut pas rappeler.

La normalisation SQL et la normalisation Python sont écrites côte à côte et
doivent rester identiques : le SQL présélectionne, le Python tranche. Pour
le nom, la présélection est LARGE (un mot du nom du candidat dans le nom
plié de la fiche, `_mots_de_preselection`) : « DOUCET » doit trouver « GUILLOT
EPSE DOUCET », que l'égalité ne ramènerait pas.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Utilisateur
from app.services.normalisation_identite import (
    meme_nom,
    mots_soudes,
    normaliser_nom,
    prenoms_compatibles,
)
from app.services.personnes import (
    CONSEILLER_NOM,
    joindre_conseiller,
    restreindre_au_perimetre,
)

# Majuscules ET minuscules : `lower()` de Postgres dépend du LC_CTYPE de la
# base et peut laisser « É » intact. On ôte l'accent d'abord, on baisse la
# casse ensuite, et seul l'ASCII reste à baisser.
_ACCENTUES = "àáâãäåçèéêëìíîïñòóôõöùúûüýÿÀÁÂÃÄÅÇÈÉÊËÌÍÎÏÑÒÓÔÕÖÙÚÛÜÝ"
_NUS = "aaaaaaceeeeiiiinooooouuuuyyAAAAAACEEEEIIIINOOOOOUUUUY"
_TABLE_ACCENTS = str.maketrans(_ACCENTUES, _NUS)

CHIFFRES_CLE_TELEPHONE = 9


def cle_email(valeur: str | None) -> str | None:
    cle = (valeur or "").strip().lower()
    return cle or None


def cle_telephone(valeur: str | None) -> str | None:
    chiffres = re.sub(r"[^0-9]", "", valeur or "")
    if len(chiffres) < CHIFFRES_CLE_TELEPHONE:
        return None
    return chiffres[-CHIFFRES_CLE_TELEPHONE:]


def cle_nom(valeur: str | None) -> str | None:
    cle = re.sub(r"[^a-z]", "", (valeur or "").translate(_TABLE_ACCENTS).lower())
    return cle or None


def _sql_email(colonne: sa.ColumnElement) -> sa.ColumnElement:
    return sa.func.lower(sa.func.trim(colonne))


def _sql_chiffres(colonne: sa.ColumnElement) -> sa.ColumnElement:
    return sa.func.regexp_replace(sa.func.coalesce(colonne, ""), "[^0-9]", "", "g")


def _sql_nom(colonne: sa.ColumnElement) -> sa.ColumnElement:
    return sa.func.regexp_replace(
        sa.func.lower(sa.func.translate(colonne, _ACCENTUES, _NUS)),
        "[^a-z]",
        "",
        "g",
        # Typée : `contains` (présélection par mot) n'existe que sur un texte.
        type_=sa.Text,
    )


def _mots_de_preselection(nom: str | None) -> set[str]:
    """Les mots du nom (particules soudées, `cle_nom`) qui présélectionnent
    en SQL. `meme_nom` exige qu'un nom ait tous ses mots dans l'autre, dont
    un d'au moins trois lettres : un tel mot est un mot du candidat ET une
    sous-chaîne du nom plié de la fiche. Deux noms égaux sans mot de trois
    lettres passent par l'égalité du nom plié.

    Les mots BRUTS s'y ajoutent : « Saint » devient « st » une fois soudé
    (« St Pierre » -> « stpierre »), et la fiche « Saint-Pierre » pliée
    (« saintpierre ») ne contient pas « stpierre » ; elle contient
    « pierre »."""
    mots = set(mots_soudes(nom)) | set(normaliser_nom(nom).split())
    return {
        cle
        for mot in mots
        if (cle := cle_nom(mot)) is not None and len(cle) >= 3
    }


@dataclass(frozen=True)
class Candidat:
    """Une personne qu'on s'apprête à créer : ligne d'import ou saisie."""

    nom: str | None
    prenom: str | None = None
    telephone: str | None = None
    email: str | None = None
    # Facultative : elle ne fait jamais clé, elle SÉPARE deux homonymes
    # (`meme_personne_par_le_nom`).
    date_naissance: date | None = None

    def cles(self) -> dict[str, str]:
        """Les clés qui se comparent à l'égalité : l'email et le téléphone.
        Le nom se compare par `meme_personne_par_le_nom`."""
        cles: dict[str, str] = {}
        if (email := cle_email(self.email)) is not None:
            cles["email"] = email
        if (telephone := cle_telephone(self.telephone)) is not None:
            cles["telephone"] = telephone
        return cles


def meme_personne_par_le_nom(a: Candidat, b: Candidat) -> bool:
    """Le critère « nom » : même nom (`meme_nom`), prénoms compatibles
    (`prenoms_compatibles`, « Rose » ~ « Rose-Marie »), et ni date de
    naissance ni email présents des deux côtés et différents.

    Un prénom absent ne fait jamais clé (`prenoms_compatibles` rend faux) :
    deux MARTIN ne sont pas une personne."""
    if not (meme_nom(a.nom, b.nom) and prenoms_compatibles(a.prenom, b.prenom)):
        return False
    for gauche, droite in (
        (cle_email(a.email), cle_email(b.email)),
        (a.date_naissance, b.date_naissance),
    ):
        if gauche is not None and droite is not None and gauche != droite:
            return False
    return True


@dataclass
class Correspondance:
    """Une fiche existante qui ressemble au candidat, et sur quoi."""

    personne_id: uuid.UUID
    nom: str
    prenom: str | None
    statut: str
    archive: bool
    conseiller_nom: str | None
    criteres: list[str]


@dataclass
class Verdict:
    """Le doublon d'UN candidat : `rang` dans la liste reçue (base 0),
    `doublon_de_rang` s'il répète un candidat précédent de la même liste,
    `correspondances` s'il ressemble à des fiches existantes."""

    rang: int
    doublon_de_rang: int | None = None
    criteres_internes: list[str] = field(default_factory=list)
    correspondances: list[Correspondance] = field(default_factory=list)


_ORDRE_CRITERES = ("email", "telephone", "nom")


def chercher_doublons(
    session: SessionSql,
    utilisateur: Utilisateur,
    candidats: list[Candidat],
    cabinet_id: uuid.UUID | None = None,
) -> list[Verdict]:
    """Les verdicts des seuls candidats qui ont un doublon, dans l'ordre.

    Une requête pour toute la liste (un import fait jusqu'à 500 lignes), pas
    une par candidat. `cabinet_id` resserre au cabinet où les candidats
    entreront : un admin de groupe qui importe pour un cabinet ne se voit pas
    refuser la personne qu'un autre cabinet connaît, c'est une autre relation
    client."""
    cles = [c.cles() for c in candidats]

    # Doublons internes : la première ligne qui porte une clé la garde ; pour
    # le nom, la première ligne antérieure qui désigne la même personne.
    # Limite connue : comparaison deux à deux, 125 000 au plus pour les 500
    # lignes du plafond d'import : environ 0,16 s (normalisations mémoïsées,
    # `normalisation_identite`). Évolution possible : un index par mot du nom
    # si le plafond monte.
    premiere: dict[tuple[str, str], int] = {}
    verdicts: dict[int, Verdict] = {}
    for rang, cles_ligne in enumerate(cles):
        for critere in _ORDRE_CRITERES:
            if critere == "nom":
                anterieur = next(
                    (
                        j
                        for j in range(rang)
                        if meme_personne_par_le_nom(candidats[j], candidats[rang])
                    ),
                    None,
                )
                if anterieur is None:
                    continue
            elif critere not in cles_ligne:
                continue
            else:
                anterieur = premiere.get((critere, cles_ligne[critere]))
                if anterieur is None:
                    premiere[(critere, cles_ligne[critere])] = rang
                    continue
            verdict = verdicts.setdefault(rang, Verdict(rang=rang))
            if verdict.doublon_de_rang is None:
                verdict.doublon_de_rang = anterieur
            if anterieur == verdict.doublon_de_rang:
                verdict.criteres_internes.append(critere)

    emails = {c["email"] for c in cles if "email" in c}
    telephones = {c["telephone"] for c in cles if "telephone" in c}
    # Le nom présélectionne sur le nom plié de la fiche, et seulement quand
    # le candidat porte un prénom : sans lui, le nom ne fait jamais clé.
    avec_prenom = [c for c in candidats if cle_nom(c.prenom) is not None]
    noms_plies = {nom for c in avec_prenom if (nom := cle_nom(c.nom)) is not None}
    mots_des_noms = {mot for c in avec_prenom for mot in _mots_de_preselection(c.nom)}
    conditions = []
    if emails:
        conditions.append(_sql_email(Personne.email).in_(emails))
    if telephones:
        chiffres = _sql_chiffres(Personne.telephone)
        conditions.append(
            sa.and_(
                sa.func.length(chiffres) >= CHIFFRES_CLE_TELEPHONE,
                sa.func.right(chiffres, CHIFFRES_CLE_TELEPHONE).in_(telephones),
            )
        )
    if noms_plies:
        nom_plie = _sql_nom(Personne.nom)
        conditions.append(
            sa.and_(
                Personne.prenom.is_not(None),
                sa.or_(
                    nom_plie.in_(noms_plies),
                    *(nom_plie.contains(mot) for mot in sorted(mots_des_noms)),
                ),
            )
        )
    if conditions:
        requete = joindre_conseiller(
            sa.select(
                Personne.id,
                Personne.nom,
                Personne.prenom,
                Personne.statut,
                Personne.archive,
                Personne.telephone,
                Personne.email,
                Personne.date_naissance,
                CONSEILLER_NOM,
            ).where(sa.or_(*conditions))
        ).order_by(Personne.nom, Personne.prenom, Personne.id)
        requete = restreindre_au_perimetre(session, requete, utilisateur)
        if cabinet_id is not None:
            requete = requete.where(Personne.cabinet_id == cabinet_id)
        existantes = session.execute(requete).all()
    else:
        existantes = []

    for ligne in existantes:
        existante = Candidat(
            nom=ligne.nom,
            prenom=ligne.prenom,
            telephone=ligne.telephone,
            email=ligne.email,
            date_naissance=ligne.date_naissance,
        )
        cles_existante = existante.cles()
        for rang, cles_ligne in enumerate(cles):
            criteres = [
                critere
                for critere in _ORDRE_CRITERES
                if (
                    meme_personne_par_le_nom(existante, candidats[rang])
                    if critere == "nom"
                    else critere in cles_ligne
                    and cles_existante.get(critere) == cles_ligne[critere]
                )
            ]
            if not criteres:
                continue
            verdicts.setdefault(rang, Verdict(rang=rang)).correspondances.append(
                Correspondance(
                    personne_id=ligne.id,
                    nom=ligne.nom,
                    prenom=ligne.prenom,
                    statut=ligne.statut,
                    archive=ligne.archive,
                    conseiller_nom=ligne.conseiller_nom,
                    criteres=criteres,
                )
            )
    return [verdicts[rang] for rang in sorted(verdicts)]
