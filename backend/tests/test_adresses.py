"""Autocomplétion d'adresse."""

import io
import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.services import adresses

REPONSE_BAN = {
    "features": [
        {"properties": {"label": "10 Rue de la Paix 75002 Paris", "name": "10 Rue de la Paix",
                        "postcode": "75002", "city": "Paris"}},
        {"properties": {"label": "Rue de la Paix 69002 Lyon", "name": "Rue de la Paix",
                        "postcode": "69002", "city": "Lyon"}},
    ]
}


def _reponse(corps: dict):
    return io.BytesIO(json.dumps(corps).encode("utf-8"))


def test_suggere_des_adresses_completes() -> None:
    with patch("app.services.adresses.urllib.request.urlopen", return_value=_reponse(REPONSE_BAN)):
        resultat = adresses.suggerer("10 rue de la paix")
    assert resultat[0] == {
        "libelle": "10 Rue de la Paix 75002 Paris", "adresse": "10 Rue de la Paix",
        "code_postal": "75002", "ville": "Paris",
    }
    assert len(resultat) == 2


def test_trop_court_ne_part_pas_chez_le_service() -> None:
    with patch("app.services.adresses.urllib.request.urlopen") as appel:
        assert adresses.suggerer("10") == []
    appel.assert_not_called()


def test_une_panne_du_service_ne_bloque_pas_la_saisie() -> None:
    with patch("app.services.adresses.urllib.request.urlopen", side_effect=OSError("hors ligne")):
        assert adresses.suggerer("10 rue de la paix") == []


def test_route_authentifiee(client: TestClient) -> None:
    with patch("app.services.adresses.urllib.request.urlopen", return_value=_reponse(REPONSE_BAN)):
        reponse = client.get("/api/v1/adresses/suggestions", params={"q": "10 rue de la paix"})
    assert reponse.status_code == 200
    assert reponse.json()["elements"][0]["ville"] == "Paris"
