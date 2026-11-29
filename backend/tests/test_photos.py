"""Photo de profil d'une personne : `telecharger_photo` est
mockée, aucun test ne fait d'appel réseau réel."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_cabinet, make_lead


def test_photo_ok_avec_le_bon_content_type(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    lead = make_lead(session)
    lead.photo_url = f"/api/v1/personnes/{lead.id}/photo"
    session.flush()
    monkeypatch.setattr(
        "app.routers.photos.telecharger_photo",
        lambda personne_id: (b"contenu-photo", "image/png"),
    )

    reponse = client.get(f"/api/v1/personnes/{lead.id}/photo")

    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.content == b"contenu-photo"


def test_photo_hors_perimetre_404(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    autre_cabinet = make_cabinet(session)
    lead = make_lead(session, cabinet_id=autre_cabinet.id)
    lead.photo_url = f"/api/v1/personnes/{lead.id}/photo"
    session.flush()

    def storage_jamais_appele(personne_id):
        raise AssertionError("Storage appelé avant le contrôle de périmètre")

    monkeypatch.setattr("app.routers.photos.telecharger_photo", storage_jamais_appele)

    reponse = client.get(f"/api/v1/personnes/{lead.id}/photo")

    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_photo_personne_sans_photo_404(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = client.get(f"/api/v1/personnes/{lead.id}/photo")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_photo_anonyme_401(
    client_anonyme: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    lead.photo_url = f"/api/v1/personnes/{lead.id}/photo"
    session.flush()
    assert client_anonyme.get(f"/api/v1/personnes/{lead.id}/photo").status_code == 401
