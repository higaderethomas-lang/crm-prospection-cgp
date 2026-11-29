"""Le Drive du conseiller déduplique comme le portail.

Un même fichier déposé deux fois au Drive d'un client ne fait pas deux
lignes identiques, comme le portail du client répond « déjà reçue » sur le
même geste.
"""

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from tests.factories import make_personne
from tests.test_pieces_dossier import _mock_stockage_pieces


def _deposer(client: TestClient, personne_id, contenu: bytes, nom: str = "der-signe.pdf"):
    return client.post(
        f"/api/v1/personnes/{personne_id}/pieces",
        data={"type": "autre"},
        files={"fichier": (nom, contenu, "application/pdf")},
    )


def _pieces(session: SessionSql, personne_id) -> int:
    return session.execute(
        sa.select(sa.func.count(PieceDossier.id)).where(
            PieceDossier.personne_id == personne_id
        )
    ).scalar_one()


def test_le_meme_fichier_ne_fait_pas_deux_pieces(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, nom="Mallet", prenom="Bertrand")
    contenu = b"%PDF-1.4 exemplaire signe"
    assert _deposer(client, personne.id, contenu).status_code == 201
    second = _deposer(client, personne.id, contenu, nom="copie.pdf")
    assert second.status_code == 409, second.text
    erreur = second.json()["erreur"]
    assert erreur["code"] == "piece_deja_presente"
    assert erreur["message"].startswith("Ce fichier est déjà au dossier : « der-signe.pdf »")
    assert _pieces(session, personne.id) == 1


def test_un_autre_contenu_entre(session: SessionSql, client: TestClient, monkeypatch) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, nom="Mallet", prenom="Bertrand")
    assert _deposer(client, personne.id, b"%PDF-1.4 un").status_code == 201
    assert _deposer(client, personne.id, b"%PDF-1.4 deux").status_code == 201
    assert _pieces(session, personne.id) == 2


def test_une_piece_supprimee_ne_bloque_pas(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, nom="Mallet", prenom="Bertrand")
    contenu = b"%PDF-1.4 redepose"
    cree = _deposer(client, personne.id, contenu).json()
    assert client.delete(f"/api/v1/pieces/{cree['id']}").status_code in (200, 204)
    assert _deposer(client, personne.id, contenu).status_code == 201
