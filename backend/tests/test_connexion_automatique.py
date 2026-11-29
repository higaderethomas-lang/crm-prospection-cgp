"""Connexion automatique (`POST /auth/connexion-automatique`) : le jeton du
compte `CONNEXION_AUTOMATIQUE`, sans mot de passe, au poste local seulement."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.db import obtenir_session
from app.main import app
from app.models.organisation import Cabinet
from tests.factories import make_utilisateur
from tests.socle import ID_CABINET_DEV

CHEMIN = "/api/v1/auth/connexion-automatique"


@pytest.fixture
def client_local(session: SessionSql) -> Iterator[TestClient]:
    app.dependency_overrides[obtenir_session] = lambda: session
    yield TestClient(app, client=("127.0.0.1", 50000))
    app.dependency_overrides.clear()


def _compte(session: SessionSql, **champs):
    utilisateur = make_utilisateur(session, cabinet=session.get(Cabinet, ID_CABINET_DEV))
    for champ, valeur in champs.items():
        setattr(utilisateur, champ, valeur)
    session.flush()
    return utilisateur


def test_desactivee_sans_reglage(
    client_local: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reglages, "connexion_automatique", None)
    reponse = client_local.post(CHEMIN)
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "connexion_automatique_desactivee"


def test_rend_un_jeton_qui_ouvre_l_api(
    client_local: TestClient, session: SessionSql, monkeypatch: pytest.MonkeyPatch
) -> None:
    utilisateur = _compte(session)
    monkeypatch.setattr(reglages, "connexion_automatique", utilisateur.email.upper())
    reponse = client_local.post(CHEMIN)
    assert reponse.status_code == 200, reponse.text
    jeton = reponse.json()["jeton"]
    leads = client_local.get("/api/v1/leads", headers={"Authorization": f"Bearer {jeton}"})
    assert leads.status_code == 200, leads.text


def test_refusee_hors_du_poste_local(
    client_anonyme: TestClient, session: SessionSql, monkeypatch: pytest.MonkeyPatch
) -> None:
    utilisateur = _compte(session)
    monkeypatch.setattr(reglages, "connexion_automatique", utilisateur.email)
    reponse = client_anonyme.post(CHEMIN)
    assert reponse.status_code == 403
    assert reponse.json()["erreur"]["code"] == "connexion_automatique_hors_poste"


def test_compte_inconnu_ou_inactif(
    client_local: TestClient, session: SessionSql, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reglages, "connexion_automatique", "personne@exemple.fr")
    assert client_local.post(CHEMIN).status_code == 404

    inactif = _compte(session, actif=False)
    monkeypatch.setattr(reglages, "connexion_automatique", inactif.email)
    reponse = client_local.post(CHEMIN)
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "connexion_automatique_compte_inconnu"
