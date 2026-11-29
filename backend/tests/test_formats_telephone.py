"""Le téléphone imprimé, regroupé comme à l'écran."""
import pytest

from app.services.rapports import formats


@pytest.mark.parametrize(("saisi", "attendu"), [
    ("0611223344", "06 11 22 33 44"),
    ("06.11.22.33.44", "06 11 22 33 44"),
    ("+33611223344", "+33 6 11 22 33 44"),
    ("0033611223344", "+33 6 11 22 33 44"),
    ("+41 22 123 45 67", "+41 22 123 45 67"),
    ("06 11 22 33 44 poste 12", "06 11 22 33 44 poste 12"),
    ("", ""),
    (None, ""),
])
def test_telephone_francais_regroupe_par_paires(saisi, attendu):
    assert formats.telephone(saisi) == attendu
