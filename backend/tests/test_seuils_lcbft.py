"""Les seuils LCB-FT réglables par la conformité du cabinet (ils évoluent),
sans ce qui touchait l'adéquation et les actes de gestion."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet
from app.services import seuils_lcbft
from tests.socle import ID_CABINET_DEV

URL = "/api/v1/reglages/parametres-lcbft"


def _seuil(corps: dict, cle: str) -> dict:
    return next(s for s in corps["seuils"] if s["cle"] == cle)


def test_ppe_et_non_resident_ne_se_reglent_pas(client: TestClient) -> None:
    """PPE et non-résident déclenchent dès le premier euro : ce sont des règles,
    pas des seuils. Le réglage les refuse."""
    for cle in ("ppe", "non_resident", "remboursement_avance"):
        reponse = client.put(URL, json={"parametres": {cle: 1}})
        assert reponse.status_code == 422, cle


def test_fusionner_ignore_ce_qui_est_abime() -> None:
    effectifs = seuils_lcbft.fusionner(
        {"versement": 100_000, "inconnu": 1, "avance": "abc", "retrait": True}
    )
    assert effectifs.versement == 100_000
    assert effectifs.avance == seuils_lcbft.PAR_DEFAUT.avance
    assert effectifs.retrait == seuils_lcbft.PAR_DEFAUT.retrait


def test_l_ecran_recoit_libelles_defauts_et_bornes(client: TestClient) -> None:
    corps = client.get(URL).json()
    assert [s["cle"] for s in corps["seuils"]] == list(seuils_lcbft.CLES)
    for seuil in corps["seuils"]:
        assert seuil["libelle"] and seuil["min"] == 1 and seuil["max"] == seuils_lcbft.BORNE_MAX
        assert seuil["valeur"] == seuil["defaut"]
    assert corps["cabinet_nom"]


def test_le_cabinet_sert_ses_seuils(client: TestClient, session: SessionSql) -> None:
    brut = client.get(URL)
    assert brut.status_code == 200, brut.text
    assert _seuil(brut.json(), "versement")["valeur"] == 150_000
    reponse = client.put(URL, json={"parametres": {"versement": 100_000}})
    assert reponse.status_code == 200, reponse.text
    versement = _seuil(reponse.json(), "versement")
    assert (versement["valeur"], versement["defaut"]) == (100_000, 150_000)
    assert reponse.json()["modifiable"] is True
    session.expire_all()
    # Seule la surcharge est stockée.
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_lcbft == {"versement": 100_000}
    assert seuils_lcbft.du_cabinet(session, ID_CABINET_DEV).versement == 100_000


def test_null_revient_au_defaut(client: TestClient, session: SessionSql) -> None:
    client.put(URL, json={"parametres": {"versement": 100_000, "avance": 90_000}})
    reponse = client.put(URL, json={"parametres": {"versement": None}})
    assert _seuil(reponse.json(), "versement")["valeur"] == 150_000
    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_lcbft == {"avance": 90_000}
    client.put(URL, json={"parametres": {"avance": None}})
    session.expire_all()
    assert session.get(Cabinet, ID_CABINET_DEV).parametres_lcbft is None


@pytest.mark.parametrize(
    "corps",
    [
        {"parametres": {"seuil_inconnu": 1}},
        {"parametres": {"versement": "abc"}},
        {"parametres": {"versement": True}},
        {"parametres": {"versement": 0}},
        {"parametres": {"versement": -5}},
        {"parametres": {"versement": 1_000_000_000}},
        {"parametres": {"versement": 1000.5}},
        {"seuils": {}},
    ],
)
def test_un_reglage_invalide_est_refuse(client: TestClient, corps: dict) -> None:
    reponse = client.put(URL, json=corps)
    assert reponse.status_code == 422, reponse.text
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
