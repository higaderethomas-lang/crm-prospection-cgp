"""L'élision « de » / « d' » devant un nom, côté serveur.

Rejoue `tests/fixtures/cas-elisions.json` contre `rapports.formats.de` ; le front
rejoue les mêmes cas contre `lib/noms.deNom`
(`frontend/src/test/cas-elisions-partages.test.ts`). Une règle, deux
écritures, un seul jeu de cas : elles ne peuvent pas diverger sans rougir.
"""

import json
from pathlib import Path

import pytest

from app.services.rapports import formats

FICHIER_CAS = Path(__file__).resolve().parent / "fixtures" / "cas-elisions.json"
CAS = json.loads(FICHIER_CAS.read_text(encoding="utf-8"))["cas"]


@pytest.mark.parametrize("cas", CAS, ids=[c["nom"].strip() for c in CAS])
def test_l_elision_suit_les_cas_partages(cas: dict) -> None:
    assert formats.de(cas["nom"]) == cas["attendu"]
