"""Lecture déterministe d'un tableau d'amortissement de prêt.

Comme les relevés de placement, un tableau d'amortissement décrit **une
ligne de plus** du bilan : un crédit de `creditsEnCours`, pas un champ
scalaire.

**Le capital restant dû se CALCULE, il ne se lit pas.** L'extraire du
tableau est fragile : la dernière ligne d'un tableau d'amortissement vaut
zéro, et c'est elle qu'une recherche naïve ramasse. À partir des quatre
caractéristiques du prêt, le calcul est exact et daté du jour.
"""

import re
from datetime import date

from pydantic import BaseModel

from app.services.horloge import aujourdhui_paris
from app.services.lecture_pieces.communs import (
    _NOMBRE_QUELCONQUE,
    parser_date_fr,
    parser_montant,
    sans_accents,
    valeur_apres_ancre,
)

# Le tableau visé dans `FicheData`.
CHAMP_CREDITS = "creditsEnCours"

_DUREE_MOIS = re.compile(r"(\d{2,3})\s*mois")

_LIBELLES_PRET = [
    "preteur", "emprunteur", "numero de pret", "numero du pret",
    "capital initial emprunte", "capital emprunte", "capital initial",
    "montant du pret", "taux nominal", "taux annuel effectif global",
    "taeg", "duree", "date de la premiere echeance", "premiere echeance",
    "date de la derniere echeance", "derniere echeance", "mensualite",
    "mensualite hors assurance", "cout de l'assurance emprunteur",
    "assurance emprunteur", "echeance", "capital restant du",
]

_LIBELLES_TYPE_PRET = [
    ("Prêt in fine", "in fine"),
    ("Prêt immobilier", "immobilier"),
    ("Crédit à la consommation", "consommation"),
]


class LigneCredit(BaseModel):
    """Une ligne de `creditsEnCours`, aux clés du front.

    `attribution` reste vide : rien sur un tableau d'amortissement ne dit
    qui porte le prêt dans un couple.
    """

    type: str
    capitalRestant: str = ""
    mensualite: str = ""
    echeanceFin: str = ""
    attribution: str = ""


# Caractères lus après une ancre pour y chercher le nombre : au-delà, on
# ramasse celui du champ suivant.
_FENETRE_NOMBRE = 60


def _nombre(texte_sa: str, *ancres: str) -> float | None:
    """Nombre qui suit une ancre. Sans la prudence des montants : un taux
    nominal (« 1,25 ») et une durée sont légitimement à un ou deux
    chiffres."""
    for ancre in ancres:
        idx = texte_sa.find(sans_accents(ancre))
        if idx == -1:
            continue
        segment = texte_sa[idx + len(ancre): idx + len(ancre) + _FENETRE_NOMBRE]
        segment = re.sub(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", " ", segment)
        trouve = _NOMBRE_QUELCONQUE.search(segment)
        if trouve:
            valeur = parser_montant(trouve.group(0))
            if valeur is not None:
                return valeur
    return None


def _type_pret(texte_sa: str) -> str:
    for libelle, forme in _LIBELLES_TYPE_PRET:
        if forme in texte_sa:
            return libelle
    return "Prêt"


def _mois_ecoules(depart_iso: str, reference: date) -> int | None:
    """Échéances mensuelles honorées entre la première échéance et la date
    de référence, la première comptant pour 1 dès qu'elle est atteinte."""
    depart = date.fromisoformat(depart_iso)
    if reference < depart:
        return 0
    mois = (reference.year - depart.year) * 12 + (reference.month - depart.month)
    return mois + 1 if reference.day >= depart.day else mois


def capital_restant_du(
    capital_initial: float,
    taux_nominal_pct: float,
    duree_mois: int,
    date_premiere_echeance: str,
    type_pret: str,
    reference: date | None = None,
) -> float:
    """Capital restant dû d'un prêt à mensualités constantes, à une date.

    Calcul déterministe, aucune IA :
    `CRD_k = C0 * ((1+i)^N - (1+i)^k) / ((1+i)^N - 1)`, i taux mensuel,
    N durée totale, k échéances honorées. Taux nul : amortissement
    linéaire. Un prêt in fine garde son capital jusqu'à la dernière
    échéance, par définition.
    """
    aujourdhui = reference or aujourdhui_paris()
    k = _mois_ecoules(date_premiere_echeance, aujourdhui)
    if k is None:
        return capital_initial
    k = max(0, min(k, duree_mois))

    if type_pret == "Prêt in fine":
        return capital_initial if k < duree_mois else 0.0
    if k <= 0:
        return capital_initial
    if k >= duree_mois:
        return 0.0
    if not taux_nominal_pct:
        return capital_initial * (duree_mois - k) / duree_mois
    i = taux_nominal_pct / 100 / 12
    facteur_n = (1 + i) ** duree_mois
    facteur_k = (1 + i) ** k
    return capital_initial * (facteur_n - facteur_k) / (facteur_n - 1)


def lire_tableau_amortissement(
    texte: str, reference: date | None = None
) -> LigneCredit | None:
    """Une ligne de crédit lue dans un tableau d'amortissement, ou None.

    **Garde de conclusion** : les quatre caractéristiques du prêt
    (capital, taux, durée, première échéance) sont nécessaires au calcul
    du capital restant dû. Sans elles, la lecture serait structurellement
    partielle et l'IA fait mieux.
    """
    if not texte or not texte.strip():
        return None
    t = sans_accents(texte)
    capital = _nombre(
        t,
        "capital initial emprunte", "capital emprunte", "capital initial",
        "montant du pret",
    )
    taux = _nombre(t, "taux nominal")
    trouve_duree = _DUREE_MOIS.search(t)
    duree = int(trouve_duree.group(1)) if trouve_duree else None
    premiere = parser_date_fr(
        valeur_apres_ancre(
            texte,
            ["date de la premiere echeance", "premiere echeance"],
            libelles=_LIBELLES_PRET,
        )
    )
    if not (capital and taux is not None and duree and premiere):
        return None

    type_pret = _type_pret(t)
    crd = capital_restant_du(capital, taux, duree, premiere, type_pret, reference)
    mensualite = _nombre(t, "mensualite hors assurance", "mensualite")
    return LigneCredit(
        type=type_pret,
        capitalRestant=str(int(round(crd))),
        mensualite="" if mensualite is None else str(int(round(mensualite))),
        echeanceFin=parser_date_fr(
            valeur_apres_ancre(
                texte,
                ["date de la derniere echeance", "derniere echeance"],
                libelles=_LIBELLES_PRET,
            )
        ) or "",
    )


def resume_credit(ligne: LigneCredit) -> str:
    """Ce que le conseiller lit avant de trancher."""
    morceaux = [ligne.type]
    if ligne.capitalRestant:
        morceaux.append(f"reste {ligne.capitalRestant} EUR")
    if ligne.mensualite:
        morceaux.append(f"{ligne.mensualite} EUR par mois")
    if ligne.echeanceFin:
        morceaux.append(f"jusqu'au {ligne.echeanceFin}")
    return " · ".join(morceaux)
