"""Les moyens d'investissement du foyer,
Monsieur · Madame · « Total foyer ».

Le total est calculé (Monsieur + Madame) mais reste modifiable : une saisie à
la main prime tant qu'on ne l'efface pas (champ vidé = retour à
l'addition). Stockage dans le JSON de la fiche, sans migration :

- capacité d'épargne mensuelle : `effortEpargneMensuelPersonne1` et
  `...Personne2`, le total saisi dans `effortEpargneMensuelFoyer` ; la case
  commune d'avant (`effortEpargneMensuel`) reste dans l'addition, aucun total
  d'avant ne change ;
- enveloppe confiée : `epargneDisponibleInvestir` (le montant du foyer d'avant)
  devient le total saisi ; `epargneDisponibleInvestirPersonne1` et
  `...Personne2` s'ajoutent.

« 0 » saisi est une réponse ; rien de saisi : `None`.
Un montant négatif (donnée d'avant, import) se lit comme une case vide. Jumelle de
`lib/moyens-investissement.ts` ; corpus de parité
`tests/fixtures/cas_reference_bilan.json` (`moyens_investissement`).
"""

from __future__ import annotations

import math
from typing import Any

from app.services.montants import depuis_saisie, est_renseigne

CLES_CAPACITE = (
    "effortEpargneMensuelPersonne1",
    "effortEpargneMensuelPersonne2",
    # La case commune d'avant la ventilation par personne, la case unique
    # d'une personne seule.
    "effortEpargneMensuel",
)
CLE_CAPACITE_FOYER = "effortEpargneMensuelFoyer"

CLES_ENVELOPPE = ("epargneDisponibleInvestirPersonne1", "epargneDisponibleInvestirPersonne2")
CLE_ENVELOPPE_FOYER = "epargneDisponibleInvestir"


def case_lue(valeur: Any) -> float | None:
    """La valeur d'une case, `None` si elle est vide ou négative. Jumelle
    de `caseLue`."""
    if not est_renseigne(valeur):
        return None
    montant = depuis_saisie(valeur)
    # « -0 » est zéro, pas un négatif (+ 0.0 : jamais « -0 » imprimé).
    return None if montant < 0 else montant + 0.0


def _total(fiche: dict[str, Any], cles: tuple[str, ...], foyer: str) -> float | None:
    manuel = case_lue(fiche.get(foyer))
    if manuel is not None:
        return manuel
    valeurs = [case_lue(fiche.get(cle)) for cle in cles]
    if all(valeur is None for valeur in valeurs):
        return None
    return sum(valeur or 0.0 for valeur in valeurs)


def capacite_mensuelle_du_foyer(fiche: dict[str, Any]) -> float | None:
    """La capacité d'épargne mensuelle du foyer qui fait foi (€/mois)."""
    return _total(fiche, CLES_CAPACITE, CLE_CAPACITE_FOYER)


def enveloppe_confiee(fiche: dict[str, Any]) -> float | None:
    """L'enveloppe que le client confie pour la préconisation (€)."""
    return _total(fiche, CLES_ENVELOPPE, CLE_ENVELOPPE_FOYER)


def par_personne(fiche: dict[str, Any], cle: str) -> float | None:
    """La case d'une personne (`...Personne1`, `...Personne2`), ou `None`
    quand rien n'y est saisi. L'imprimé ventile
    Monsieur · Madame · Total foyer comme l'écran."""
    return depuis_saisie(fiche.get(cle)) if est_renseigne(fiche.get(cle)) else None


def part_du_patrimoine_financier(montant: float | None, patrimoine_financier: float) -> int | None:
    """« soit X % du patrimoine financier » : la part de l'enveloppe confiée,
    arrondie à l'entier (la moitié vers le haut, comme `Math.round` de
    l'écran). `None` sans montant positif ou sans patrimoine financier ; elle
    peut dépasser 100 % (indicatif). Jumelle de `partDuPatrimoineFinancier`
    (`lib/objectifs-r1.ts`) ; corpus `moyens_investissement.parts`."""
    if montant is None or not montant > 0 or not patrimoine_financier > 0:
        return None
    return math.floor(montant / patrimoine_financier * 100 + 0.5)
