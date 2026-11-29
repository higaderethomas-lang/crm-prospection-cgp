"""Annuler l'envoi d'un document l'annule aussi chez Yousign.

Le geste du document seul doit parler au prestataire
(`SignatureYousign.annuler`, comme l'enveloppe) : sinon le client pourrait
encore signer un document retiré. La demande Yousign est celle de
l'ENVELOPPE : elle ne s'annule que
quand plus rien n'y attend.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.test_enveloppe_signature import (  # noqa: F401 (fixtures)
    _corps,
    _document,
    couple,
    prestataire,
    stockage_muet,
)


def _envoyer(client: TestClient, couple) -> tuple[str, str]:
    personne, conjoint = couple
    der = _document(client, personne.id, "der")
    lcb = _document(client, personne.id, "rapport_lcb_ft")
    r = client.post(
        f"/api/v1/personnes/{personne.id}/enveloppes-signature",
        json=_corps(personne, conjoint, der, lcb),
    )
    assert r.status_code == 201, r.text
    return der, lcb


def _annuler(client: TestClient, document_id: str) -> None:
    r = client.post(f"/api/v1/documents-reglementaires/{document_id}/signature/annuler")
    assert r.status_code == 200, r.text


def test_le_dernier_document_retire_annule_la_demande_chez_yousign(
    client: TestClient, session: SessionSql, couple, stockage_muet, prestataire
) -> None:
    der, lcb = _envoyer(client, couple)

    # Le DER retiré, le LCB-FT attend encore : la demande vit.
    _annuler(client, der)
    assert prestataire["annulations"] == []

    # Plus rien n'attend : la demande s'annule chez le prestataire.
    _annuler(client, lcb)
    assert prestataire["annulations"] == ["sr_enveloppe"]
