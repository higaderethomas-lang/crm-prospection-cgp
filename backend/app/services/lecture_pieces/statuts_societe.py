"""Lecture déterministe des statuts d'une société (SCI, SELARL, SARL...).

**Ce que cette pièce établit, et que rien d'autre du dossier ne porte :
l'OBJET SOCIAL et la RÉPARTITION DES PARTS.** Le Kbis dit ce que la société
est aux yeux du greffe ; les statuts disent ce qu'elle fait, à qui elle
appartient, et sous quel régime fiscal elle vit. Ce sont les trois
questions du volet patrimoine professionnel de la fiche, et elles se
saisiraient à la main sur un document qui les écrit noir sur blanc (treize
champs imprimés, mesurés par `tools/mesurer_lecture_pieces`).

## Pourquoi ce document ne se lit pas comme les autres

Un acte notarié n'est pas un tableau à deux colonnes : c'est de la PROSE
ARTICULÉE. Les valeurs n'y suivent pas un libellé, elles vivent dans une
phrase dont la tournure est, elle, figée par l'usage notarial :

    Article 2 - Dénomination
    La société a pour dénomination : SCI Foch Patrimoine.
    Article 3 - Objet
    La société a pour objet : l'acquisition, l'administration...
    Article 4 - Siège social
    Le siège social est fixé au 8 avenue Foch, 44000 Nantes.
    Article 13 - Gérance
    La société est gérée et administrée par Monsieur Karim Benali...

Les ancres sont donc des TOURNURES (« a pour dénomination », « est gérée et
administrée par ») et non des intitulés de rubrique. Elles sont aussi
stables : elles viennent des modèles d'actes, pas de la fantaisie du
rédacteur.

## Deux refus, et ils comptent autant que les lectures

**Le capital social n'est PAS la valorisation de la société.** C'est le
refus que le lecteur de Kbis a déjà posé, et pour la même raison : le
capital d'une SCI créée à 1 000 euros ne dit rien de la valeur des parts du
client dix ans plus tard, et les confondre gonflerait - ou écraserait - un
patrimoine. Le capital se propose en INFORMATION, jamais dans
`valorisationSociete`.

**Le pourcentage de détention ne se propose pas non plus.** Les statuts
donnent la répartition (« 800 parts, 80 % » à l'une, « 200 parts, 20 % » à
l'autre) mais ne disent pas laquelle de ces personnes est le client du
dossier : c'est le CRM qui le sait, pas le document. La répartition part
donc en information, lisible d'un coup d'oeil, et le conseiller pose le
chiffre. Rapprocher l'associé de la personne du dossier reste à faire : il
demande la base, que ce module n'a pas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.services.lecture_pieces.communs import parser_montant, sans_accents
from app.services.lecture_pieces.formes_juridiques import sigle_de_forme

# Ce qui fait qu'un document EST des statuts. Le titre en tête suffit, sinon
# deux tournures d'acte : un contrat commercial cite « les statuts de la
# société » sans en être un.
LIGNES_DE_TITRE = 25

_TITRES = ("statuts", "statuts mis a jour", "statuts constitutifs")

_TOURNURES = (
    "a pour denomination",
    "a pour objet",
    "siege social est fixe",
    "geree et administree par",
    "capital social est fixe",
    "il est forme entre les proprietaires des parts",
    "les soussignes",
)
_TOURNURES_MINIMUM = 2

# « La société a pour dénomination : X. » La valeur court jusqu'au point,
# jamais au-delà : la phrase suivante ouvre un autre article.
_DENOMINATION = re.compile(r"a pour denomination\s*:?\s*", re.I)
_OBJET = re.compile(r"a pour objet\s*:?\s*", re.I)
_SIEGE = re.compile(r"siege social est (?:fixe|etabli)\s*(?:au|a|:)?\s*", re.I)
_GERANCE = re.compile(
    r"(?:geree et administree|administree|dirigee|representee) par\s+", re.I
)
_CAPITAL = re.compile(
    r"capital(?:\s+social)?\s+(?:est\s+fixe\s+a\s+la\s+somme\s+de\s+|de\s+)", re.I
)

# La forme juridique du sous-titre : « Société civile immobilière au capital
# de 1 000 euros ». Ce qui précède « au capital » est la forme.
_FORME_AU_CAPITAL = re.compile(r"^(.{6,90}?)\s+au capital", re.I)

# Une ligne de répartition : « Madame Camille Roux, née le 30 mars 1990 à
# Bordeaux 800 80 % ». Le pourcentage la termine, c'est lui qui la reconnaît.
_LIGNE_REPARTITION = re.compile(r"^(.{4,90}?)\s+(\d{1,6})\s+(\d{1,3})\s*%\s*$")

# Le régime fiscal, dans la tournure de l'article dédié.
_REGIMES = (
    ("IS", ("impot sur les societes", "soumise a l'is", "regime de l'is")),
    ("IR", ("impot sur le revenu", "semi transparence", "article 8 du code general")),
)

_CIVILITES = re.compile(r"^(?:monsieur|madame|mademoiselle|m\.|mme|mlle)\s+", re.I)


class ChampsStatuts(BaseModel):
    """Schéma d'annotation des statuts, et INVITE de l'extraction IA.

    Les `description` SONT le prompt. Elles
    demandent ce que l'acte écrit, jamais ce qu'on aimerait en déduire :
    ni la valeur de la société, ni la part du client.
    """

    denomination: str | None = Field(
        None, description="Dénomination sociale exacte, telle que l'article la donne"
    )
    forme_juridique: str | None = Field(
        None, description="Forme juridique en toutes lettres (société civile immobilière...)"
    )
    objet_social: str | None = Field(
        None, description="Objet social, la phrase de l'article « Objet »"
    )
    adresse_siege: str | None = Field(
        None, description="Adresse complète du siège social"
    )
    gerant: str | None = Field(
        None, description="Nom du gérant ou du représentant légal nommé par les statuts"
    )
    capital_social: str | None = Field(
        None, description="Capital social en euros, sans séparateur ni devise"
    )
    regime_fiscal: str | None = Field(
        None, description="Régime fiscal : « IS » ou « IR ». Rien si l'acte ne le dit pas."
    )


@dataclass(frozen=True)
class Statuts:
    """Ce qu'une lecture aboutie des statuts porte."""

    denomination: str | None
    forme_juridique: str | None
    sigle_forme: str | None
    objet_social: str | None
    adresse_siege: str | None
    gerant: str | None
    capital_social: float | None
    regime_fiscal: str | None
    repartition_parts: str | None


def est_des_statuts(texte: str) -> bool:
    """Le document EST-il des statuts ?

    Le titre doit OUVRIR une ligne du haut : « les statuts de la société
    sont annexés » est une phrase de contrat, pas un titre.
    """
    if not texte:
        return False
    for ligne in [x for x in texte.splitlines() if x.strip()][:LIGNES_DE_TITRE]:
        if sans_accents(ligne.strip()).rstrip(" .:") in _TITRES:
            return True
    plat = sans_accents(texte)
    return sum(1 for t in _TOURNURES if t in plat) >= _TOURNURES_MINIMUM


def _apres(motif: re.Pattern[str], texte: str, longueur_max: int = 400) -> str | None:
    """Ce qui suit une tournure, jusqu'au point qui ferme la phrase.

    Le point est la borne parce qu'un article d'acte est une phrase : sans
    lui, l'objet social emporterait l'article suivant.
    """
    trouve = motif.search(sans_accents(texte))
    if trouve is None:
        return None
    suite = texte[trouve.end(): trouve.end() + longueur_max]
    # « 44000 Nantes. » : le point qui compte est celui qui suit une lettre,
    # pas celui d'une abréviation ni d'un numéro d'article. Il ne fait pas
    # partie de la valeur - une dénomination ne se termine pas par un point,
    # et le garder mettrait « SCI Foch Patrimoine. » dans la case du nom.
    fin = re.search(r"[a-zà-ÿ0-9]\.(?:\s|$)", suite)
    valeur = (suite[: fin.start() + 1] if fin else suite).strip(" \t:;,-")
    return " ".join(valeur.split()) or None


def _forme_juridique(texte: str) -> str | None:
    """La forme écrite du sous-titre, celle qui précède « au capital »."""
    for ligne in [x.strip() for x in texte.splitlines() if x.strip()][:LIGNES_DE_TITRE]:
        trouve = _FORME_AU_CAPITAL.match(ligne)
        if trouve and sigle_de_forme(trouve.group(1)):
            return trouve.group(1).strip()
    return None


def _capital(texte: str) -> float | None:
    trouve = _CAPITAL.search(sans_accents(texte))
    if trouve is None:
        return None
    segment = texte[trouve.end(): trouve.end() + 40]
    montant = re.match(r"[\d\s.,]+", segment)
    return parser_montant(montant.group(0)) if montant else None


def _gerant(texte: str) -> str | None:
    """Le nom qui suit « gérée et administrée par », civilité retirée.

    La valeur s'arrête à la virgule qui ouvre la description du mandat
    (« ..., nommé premier gérant pour une durée illimitée ») : la garder
    mettrait une phrase entière dans une case de nom.
    """
    trouve = _GERANCE.search(sans_accents(texte))
    if trouve is None:
        return None
    suite = texte[trouve.end(): trouve.end() + 90]
    nom = re.split(r"[,.;]", suite, maxsplit=1)[0].strip()
    nom = _CIVILITES.sub("", nom).strip()
    return nom if 3 <= len(nom) <= 60 else None


def _regime_fiscal(texte_plat: str) -> str | None:
    for regime, formes in _REGIMES:
        if any(forme in texte_plat for forme in formes):
            return regime
    return None


def _repartition(texte: str) -> str | None:
    """La répartition des parts, en une ligne lisible.

    INFORMATION seulement : le document dit qui détient quoi, il ne dit pas
    laquelle de ces personnes est le client du dossier. Le conseiller le
    sait, le document non.
    """
    lignes = []
    for ligne in texte.splitlines():
        trouve = _LIGNE_REPARTITION.match(ligne.strip())
        if trouve is None:
            continue
        associe = _CIVILITES.sub("", re.split(r",", trouve.group(1))[0].strip())
        lignes.append(f"{associe} : {trouve.group(2)} parts ({trouve.group(3)} %)")
    return " ; ".join(lignes) if lignes else None


def lire_statuts(texte: str) -> Statuts | None:
    """Les statuts lus, ou None quand on ne conclut pas.

    **Garde de conclusion** : il faut que le document soit des statuts, ET
    qu'on en tire la dénomination ou l'objet social. Un acte dont on ne lit
    que le titre n'apprend rien à la fiche, et l'IA lit mieux une rédaction
    inhabituelle.
    """
    if not texte or not texte.strip():
        return None
    if not est_des_statuts(texte):
        return None

    denomination = _apres(_DENOMINATION, texte, longueur_max=120)
    objet = _apres(_OBJET, texte)
    if not denomination and not objet:
        return None

    forme = _forme_juridique(texte)
    return Statuts(
        denomination=denomination,
        forme_juridique=forme,
        sigle_forme=sigle_de_forme(forme or denomination),
        objet_social=objet,
        adresse_siege=_apres(_SIEGE, texte, longueur_max=120),
        gerant=_gerant(texte),
        capital_social=_capital(texte),
        regime_fiscal=_regime_fiscal(sans_accents(texte)),
        repartition_parts=_repartition(texte),
    )


def propositions_statuts(lu: Statuts | None) -> dict[str, str]:
    """Ce que les statuts proposent au CGP.

    Trois champs CIBLES, qui composent une ligne du patrimoine
    professionnel (`CHAMPS_SOCIETE`) : le nom, la forme au sigle de la
    fiche, et l'activité (l'objet social, que le front nomme « activité :
    ce que l'entreprise fait, en clair »).

    Tout le reste est de l'INFORMATION, et chacune de ces exclusions porte
    son motif dans la tête du module : le capital n'est pas la
    valorisation, la répartition ne dit pas la part du CLIENT.
    """
    if lu is None:
        return {}
    champs: dict[str, object] = {
        "nomSociete": lu.denomination,
        "formeSociete": lu.sigle_forme,
        "activiteSociete": lu.objet_social,
        # Informations : elles se voient, elles n'écrivent rien.
        "forme_juridique_ecrite": lu.forme_juridique,
        "gerant": lu.gerant,
        "capital_social": (
            f"{int(lu.capital_social)} EUR" if lu.capital_social is not None else None
        ),
        "regime_fiscal": lu.regime_fiscal,
        "siege_social": lu.adresse_siege,
        "repartition_des_parts": lu.repartition_parts,
    }
    return {
        nom: str(valeur).strip()
        for nom, valeur in champs.items()
        if valeur is not None and str(valeur).strip()
    }
