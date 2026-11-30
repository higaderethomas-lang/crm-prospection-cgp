"""Le coût estimé d'un appel, en EUR HT : une estimation, jamais la facture.

Grille datée (`TARIFS_RELEVES_LE`), tarifs publics de Mistral, seul
fournisseur. Le point d'accès européen de Mistral (`mistral_ocr.MISTRAL_BASE_URL`)
facture 1,1 fois le catalogue. Taux de change figé : 1 EUR = 1,1204 USD.

Un modèle absent de la grille rend `None` : l'appel se journalise sans coût.
"""

from __future__ import annotations

import logging
from datetime import date

journal = logging.getLogger(__name__)

# La date de la grille (docs.mistral.ai/inference/pricing) : OCR 4.1 à 4 USD
# les 1 000 pages, Mistral Large à 0,5 / 1,5 USD le million de jetons.
TARIFS_RELEVES_LE = date(2026, 10, 31)

USD_POUR_UN_EURO = 1.1204
MAJORATION_ENDPOINT_UE = 1.1

# (entrée, sortie) en USD par million de jetons.
PRIX_PAR_MTOK_USD: dict[str, tuple[float, float]] = {
    "mistral-large-2512": (0.5 * MAJORATION_ENDPOINT_UE, 1.5 * MAJORATION_ENDPOINT_UE),
}
# L'OCR se facture à la page, la transcription à la minute d'audio.
PRIX_PAR_PAGE_USD: dict[str, float] = {"mistral-ocr-4-1": 0.004 * MAJORATION_ENDPOINT_UE}
PRIX_PAR_MINUTE_USD: dict[str, float] = {"voxtral-mini-2602": 0.003 * MAJORATION_ENDPOINT_UE}


def modeles_connus() -> frozenset[str]:
    return (
        frozenset(PRIX_PAR_MTOK_USD) | frozenset(PRIX_PAR_PAGE_USD) | frozenset(PRIX_PAR_MINUTE_USD)
    )


def cout_eur_ht(
    modele: str | None,
    *,
    entree: float = 0,
    sortie: float = 0,
    pages: int = 0,
    secondes: float = 0.0,
) -> float | None:
    """Coût estimé d'un appel."""
    if modele in PRIX_PAR_MTOK_USD:
        prix_entree, prix_sortie = PRIX_PAR_MTOK_USD[modele]
        usd = (entree * prix_entree + sortie * prix_sortie) / 1_000_000
    elif modele in PRIX_PAR_PAGE_USD:
        usd = pages * PRIX_PAR_PAGE_USD[modele]
    elif modele in PRIX_PAR_MINUTE_USD:
        usd = secondes / 60 * PRIX_PAR_MINUTE_USD[modele]
    else:
        journal.warning("modèle %s absent de la grille des coûts : coût non calculé", modele)
        return None
    return usd / USD_POUR_UN_EURO
