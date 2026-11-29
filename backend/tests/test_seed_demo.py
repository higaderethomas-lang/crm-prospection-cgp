"""Le seed de démonstration : idempotent, et son compte se connecte."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.seed_demo import EMAIL_DEMO, LEADS, MOT_DE_PASSE_DEMO, PROSPECTS, SOCIETES, semer


def test_seed_idempotent_et_compte_demo_connectable(
    session: SessionSql, client_anonyme: TestClient
) -> None:
    premier = semer(session)
    second = semer(session)
    assert premier == {"leads": len(LEADS), "prospects": len(PROSPECTS), "societes": len(SOCIETES)}
    assert second == {"leads": 0, "prospects": 0, "societes": 0}
    reponse = client_anonyme.post(
        "/api/v1/auth/connexion", json={"email": EMAIL_DEMO, "mot_de_passe": MOT_DE_PASSE_DEMO}
    )
    assert reponse.status_code == 200, reponse.text
