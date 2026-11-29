"""Changement de mot de passe : `POST /api/v1/mot-de-passe/changement`."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.auth import hacher_mot_de_passe, verifier_mot_de_passe
from app.models.organisation import Utilisateur
from tests.conftest import signer_jeton

ANCIEN = "Ancien-mot-de-passe"
NOUVEAU = "Nouveau-mot-de-passe"


def _avec_mot_de_passe(session: SessionSql, utilisateur: Utilisateur, provisoire=False) -> None:
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(ANCIEN)
    utilisateur.doit_changer_mdp = provisoire
    session.flush()


def test_changement_reussi_204_et_revoque_les_jetons(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    _avec_mot_de_passe(session, utilisateur_dev)
    reponse = client.post(
        "/api/v1/mot-de-passe/changement", json={"ancien": ANCIEN, "nouveau": NOUVEAU}
    )
    assert reponse.status_code == 204, reponse.text
    session.refresh(utilisateur_dev)
    assert verifier_mot_de_passe(NOUVEAU, utilisateur_dev.mot_de_passe_hash)
    assert not verifier_mot_de_passe(ANCIEN, utilisateur_dev.mot_de_passe_hash)
    # Le jeton de la requête est révoqué : il faut se reconnecter.
    assert client.get("/api/v1/leads").status_code == 401
    # Un jeton émis après la coupure passe.
    neuf = client.get("/api/v1/leads", headers={"Authorization": f"Bearer {signer_jeton()}"})
    assert neuf.status_code == 200


def test_ancien_mot_de_passe_faux_403(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    _avec_mot_de_passe(session, utilisateur_dev)
    reponse = client.post(
        "/api/v1/mot-de-passe/changement", json={"ancien": "faux", "nouveau": NOUVEAU}
    )
    assert reponse.status_code == 403
    assert reponse.json()["erreur"]["code"] == "mot_de_passe_incorrect"
    session.refresh(utilisateur_dev)
    assert verifier_mot_de_passe(ANCIEN, utilisateur_dev.mot_de_passe_hash)


def test_nouveau_trop_court_422(
    client: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    _avec_mot_de_passe(session, utilisateur_dev)
    reponse = client.post(
        "/api/v1/mot-de-passe/changement", json={"ancien": ANCIEN, "nouveau": "court"}
    )
    assert reponse.status_code == 422


def test_compte_provisoire_peut_changer_et_le_drapeau_tombe(
    client_anonyme: TestClient, session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    _avec_mot_de_passe(session, utilisateur_dev, provisoire=True)
    jeton = signer_jeton(doit_changer_mdp=True)
    reponse = client_anonyme.post(
        "/api/v1/mot-de-passe/changement",
        json={"ancien": ANCIEN, "nouveau": NOUVEAU},
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert reponse.status_code == 204, reponse.text
    session.refresh(utilisateur_dev)
    assert utilisateur_dev.doit_changer_mdp is False


def test_sans_jeton_401(client_anonyme: TestClient) -> None:
    reponse = client_anonyme.post(
        "/api/v1/mot-de-passe/changement", json={"ancien": ANCIEN, "nouveau": NOUVEAU}
    )
    assert reponse.status_code == 401
