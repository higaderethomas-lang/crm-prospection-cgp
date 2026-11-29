"""La lecture d'un montant saisi (`services/montants.depuis_saisie`), la même
que le front (`montantEnNombre`) et la base client."""

import pytest

from app.services.montants import depuis_saisie


@pytest.mark.parametrize(
    ("saisi", "lu"),
    [
        ("120000,50", 120000.5),
        ("1250.5", 1250.5),
        ("1 234,56", 1234.56),
        # Les milliers ponctuels, quand l'autre signe porte la décimale.
        ("1.234,56", 1234.56),
        ("1.234.567", 1234567.0),
        ("1,234.56", 1234.56),
        # Un seul séparateur reste la décimale : les taux du bilan.
        ("1,125", 1.125),
        ("0,345", 0.345),
        ("1.125", 1.125),
        ("", 0.0),
        ("beaucoup", 0.0),
    ],
)
def test_un_montant_saisi_se_lit_comme_a_l_ecran(saisi: str, lu: float) -> None:
    assert depuis_saisie(saisi) == pytest.approx(lu)
