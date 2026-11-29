"""Une signature ne précède pas le document qu'elle signe.

Le futur est refusé (`test_date_de_signature_future.py`), le passé aussi : un
DER généré le 19 octobre 2026 ne se confirme pas « signé le 01/01/1999 »
(l'enveloppe, le DER et le bilan s'afficheraient ainsi et le Drive les
rangerait à cette date).
La borne du bas est le jour de Paris de la génération du document.
"""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services.horloge import aujourdhui_paris
from tests.test_date_de_signature_future import _appels, _fonction
from tests.test_enveloppe_signature import (  # noqa: F401 (fixtures)
    _corps,
    _document,
    _signataires,
    couple,
    prestataire,
    stockage_muet,
)

AVANT_LE_DOCUMENT = date(1999, 1, 1).isoformat()


def _envoyer(client: TestClient, couple) -> tuple[str, str, str]:
    personne, conjoint = couple
    der = _document(client, personne.id, "der")
    lcb = _document(client, personne.id, "rapport_lcb_ft")
    r = client.post(
        f"/api/v1/personnes/{personne.id}/enveloppes-signature",
        json=_corps(personne, conjoint, der, lcb),
    )
    assert r.status_code == 201, r.text
    return r.json()["id"], der, lcb


def test_le_document_seul_et_le_signataire_constate_sont_bornes_aussi(
    client: TestClient, session: SessionSql, couple, stockage_muet, prestataire
) -> None:
    _, der, lcb = _envoyer(client, couple)

    r = client.post(
        f"/api/v1/documents-reglementaires/{der}/signature/confirmer",
        json={"date_signature": AVANT_LE_DOCUMENT},
    )
    assert r.status_code == 422, r.text

    session.expire_all()
    signataire = _signataires(session, lcb)[0]
    veille = (aujourdhui_paris() - timedelta(days=1)).isoformat()
    r = client.post(f"/api/v1/signataires/{signataire.id}/signature", json={"date": veille})
    assert r.status_code == 422, r.text


def test_les_routes_qui_datent_une_signature_de_document_appellent_la_garde() -> None:
    """Le recensement, comme celui du futur : l'enveloppe passe par son
    service (`enveloppe_signature.confirmer`), les deux autres l'appellent."""
    for module, nom in (
        ("reglementaire", "confirmer_signature"),
    ):
        assert _appels(_fonction(module, nom), "refuser_signature_avant_generation"), nom
