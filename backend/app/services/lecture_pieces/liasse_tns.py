"""Lecture déterministe d'une liasse fiscale / bilan d'indépendant.

**Ce que cette pièce établit : le REVENU PROFESSIONNEL d'un dirigeant.**
Pour un salarié, le bulletin de paie le donne et la fiche le reçoit. Pour
un TNS - gérant majoritaire, professionnel libéral,
chef d'entreprise - le revenu ne s'écrit nulle part ailleurs que sur les
comptes de sa société : rémunération de gérance et dividendes distribués.
C'est le chiffre qui commande la capacité d'épargne, le taux
d'endettement et l'intérêt d'un PER, et sans ce lecteur il se saisit à la
main (six champs imprimés).

## Où ça va, et ce qui n'y va pas

La fiche range ces deux montants PAR SOCIÉTÉ (`SocietePro.
remunerationDirigeant`, `SocietePro.dividendesPercus`), et c'est juste :
un dirigeant qui tient trois entités touche trois rémunérations, et les
sommer perdrait de quoi elles viennent.

**Le chiffre d'affaires, le résultat net et le millésime remplissent le
tableau d'exercices.** Le front les range dans un
tableau POSITIONNEL (`exercices[2]` est le dernier exercice clos,
`frontend/src/lib/exercices-societe.ts`) ; c'est `appliquer_societe` qui
fait la recomposition (`CLES_EXERCICE`), le lecteur, lui, continue de
rendre des champs plats - la seule chose qu'une extraction sait dire.
Une liasse décrit par nature un exercice CLOS : le rang N-1 est le bon.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.services.lecture_pieces.communs import (
    montant_de_rubrique,
    sans_accents,
    valeur_apres_ancre,
)
from app.services.lecture_pieces.formes_juridiques import sigle_de_forme

# Ce qui fait qu'un document EST une liasse ou un bilan. Deux marqueurs au
# moins : une lettre de mission d'expert-comptable cite « liasse fiscale »
# sans en être une, et n'aligne pas les rubriques de comptes.
_MARQUEURS = (
    "liasse fiscale",
    "bilan et compte de resultat",
    "compte de resultat",
    "bilan simplifie",
    "exercice clos",
    "chiffre d'affaires",
    "resultat net",
    "resultat courant avant impot",
    "formulaire 2065",
    "formulaire 2035",
    "cerfa 2050",
)
_MARQUEURS_MINIMUM = 2

# Les libellés IMPRIMÉS sur une liasse, pas seulement ceux qu'on cherche :
# le moteur d'ancres s'en sert pour ne jamais rendre le libellé d'à côté.
_LIBELLES = [
    "denomination", "raison sociale", "forme juridique", "exercice",
    "exercice clos le", "siren", "siret", "code ape", "activite",
    "chiffre d'affaires", "resultat net", "resultat net comptable",
    "resultat courant avant impot", "impot sur les societes",
    "remuneration du gerant", "remuneration de la gerante",
    "remuneration du dirigeant", "dividendes distribues",
    "dividendes verses", "capitaux propres", "total bilan",
]

# « Exercice 2024 », « Exercice clos le 31/12/2024 ». Le millésime est ce
# qui range le chiffre dans la bonne colonne du tableau d'exercices.
_EXERCICE = re.compile(r"exercice(?:\s+clos\s+le\s+\d{2}/\d{2}/)?\s*(20\d{2})")

class ChampsLiasseTns(BaseModel):
    """Schéma d'annotation d'une liasse, et INVITE de l'extraction IA."""

    denomination: str | None = Field(
        None, description="Dénomination sociale de l'entreprise"
    )
    forme_juridique: str | None = Field(
        None, description="Forme juridique, en sigle si le document l'écrit ainsi"
    )
    exercice: str | None = Field(
        None, description="Millésime de l'exercice, quatre chiffres"
    )
    chiffre_affaires: str | None = Field(
        None, description="Chiffre d'affaires de l'exercice, en euros"
    )
    resultat_net: str | None = Field(
        None, description="Résultat net comptable de l'exercice, en euros"
    )
    remuneration_dirigeant: str | None = Field(
        None,
        description=(
            "Rémunération versée au gérant ou au dirigeant sur l'exercice, "
            "en euros. Pas les salaires du personnel."
        ),
    )
    dividendes: str | None = Field(
        None, description="Dividendes distribués sur l'exercice, en euros"
    )


@dataclass(frozen=True)
class LiasseTns:
    """Ce qu'une lecture aboutie d'une liasse porte."""

    denomination: str | None
    forme_juridique: str | None
    sigle_forme: str | None
    exercice: int | None
    chiffre_affaires: float | None
    resultat_net: float | None
    remuneration_dirigeant: float | None
    dividendes: float | None


def est_une_liasse(texte: str) -> bool:
    if not texte:
        return False
    plat = sans_accents(texte)
    return sum(1 for marqueur in _MARQUEURS if marqueur in plat) >= _MARQUEURS_MINIMUM


def lire_liasse_tns(texte: str) -> LiasseTns | None:
    """La liasse lue, ou None quand on ne conclut pas.

    **Garde de conclusion** : sans dénomination NI aucun des quatre
    montants, la lecture n'apprendrait rien à la fiche. Un bilan est un
    document de chiffres : s'il n'en rend aucun, c'est qu'on a lu autre
    chose, et l'IA lira mieux une présentation inhabituelle.
    """
    if not texte or not texte.strip():
        return None
    if not est_une_liasse(texte):
        return None

    # La parenthèse qui NOMME la gérante (« Rémunération de la gérante
    # (Camille Roux) 72 000,00 ») s'insère au milieu du libellé de la
    # rubrique. Elle est traitée par le moteur d'ancres partagé
    # (`communs.montant_de_rubrique`, qui efface les parenthèses avant de
    # chercher le montant) : la retirer une seconde fois ici ne changeait
    # rien, et un garde en double est un garde qui dérive.
    nu = texte
    denomination = valeur_apres_ancre(
        nu, ["denomination", "raison sociale"], libelles=_LIBELLES
    )
    chiffre_affaires = montant_de_rubrique(
        nu, "chiffre d'affaires", "chiffre d'affaires net", "total des produits"
    )
    resultat_net = montant_de_rubrique(
        nu, "resultat net comptable", "resultat net", "benefice net"
    )
    remuneration = montant_de_rubrique(
        nu,
        "remuneration du gerant",
        "remuneration de la gerante",
        "remuneration du dirigeant",
        "remuneration de la dirigeante",
        "remuneration des dirigeants",
        "remuneration du president",
    )
    dividendes = montant_de_rubrique(
        nu, "dividendes distribues", "dividendes verses", "dividendes"
    )
    if denomination is None and all(
        montant is None
        for montant in (chiffre_affaires, resultat_net, remuneration, dividendes)
    ):
        return None

    forme = valeur_apres_ancre(nu, ["forme juridique"], libelles=_LIBELLES)
    trouve = _EXERCICE.search(sans_accents(texte))
    return LiasseTns(
        denomination=denomination,
        forme_juridique=forme,
        sigle_forme=sigle_de_forme(forme or denomination),
        exercice=int(trouve.group(1)) if trouve else None,
        chiffre_affaires=chiffre_affaires,
        resultat_net=resultat_net,
        remuneration_dirigeant=remuneration,
        dividendes=dividendes,
    )


def propositions_liasse_tns(lu: LiasseTns | None) -> dict[str, str]:
    """Ce qu'une liasse propose au CGP.

    Sept champs CIBLES, qui composent une ligne du patrimoine
    professionnel : le nom, la forme au sigle de la fiche, la rémunération
    du dirigeant, les dividendes perçus, et les trois champs d'exercice
    (millésime, chiffre d'affaires, résultat net) que `appliquer_societe`
    verse dans le dernier exercice clos du tableau positionnel.
    """
    if lu is None:
        return {}
    champs: dict[str, object] = {
        "nomSociete": lu.denomination,
        "formeSociete": lu.sigle_forme,
        "remunerationDirigeantSociete": _en_saisie(lu.remuneration_dirigeant),
        "dividendesPercusSociete": _en_saisie(lu.dividendes),
        "exerciceSociete": str(lu.exercice) if lu.exercice else None,
        "chiffreAffairesSociete": _en_saisie(lu.chiffre_affaires),
        "resultatNetSociete": _en_saisie(lu.resultat_net),
    }
    return {
        nom: str(valeur).strip()
        for nom, valeur in champs.items()
        if valeur is not None and str(valeur).strip()
    }


def _en_saisie(valeur: float | None) -> str | None:
    """Un montant tel que le bilan le saisit : entier quand il l'est (le
    front stocke des chaînes libres, « 72000 » et non « 72000.0 »)."""
    if valeur is None:
        return None
    return str(int(valeur)) if float(valeur).is_integer() else str(valeur)
