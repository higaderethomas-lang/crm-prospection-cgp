"""Ce qui MORD après un contrôle LCB-FT : un refus d'accompagnement proposé
bloque l'avancement et la signature.

L'outil PROPOSE le refus, il ne le prononce pas : la relation n'est
pas fermée, mais on n'avance pas et on n'envoie rien en signature tant qu'un
humain n'a pas tranché par un nouveau contrôle.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services.horloge import aujourdhui_paris
from tests.factories import make_prospect_avec_opportunite
from tests.test_lcbft_magasin import REPONSES
from tests.test_reglementaire import _document_finalise

REFUS = {**REPONSES, "gel_avoirs": "correspondance_retenue"}


def _controle(client: TestClient, personne_id, reponses: dict) -> dict:
    r = client.post(
        f"/api/v1/personnes/{personne_id}/lcbft",
        json={"modele": "lcbft_client", "reponses": reponses, "engagement": True},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_un_refus_propose_suspend_l_avancee_pas_le_recul(
    session: SessionSql, client: TestClient
) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r0")
    _controle(client, personne.id, REFUS)
    corps = {"etape_cible": "r1", "date_rdv": str(aujourdhui_paris())}
    r = client.patch(f"/api/v1/prospects/{personne.id}/etape", json=corps)
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "refus_lcbft"
    r = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r_moins_1", "date_rdv": str(aujourdhui_paris())},
    )
    assert r.status_code == 200, r.text


def test_un_refus_propose_bloque_l_envoi_en_signature(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    _controle(client, personne.id, REFUS)
    document = _document_finalise(client, personne.id, monkeypatch)
    r = client.post(f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "refus_lcbft"
    # Rien n'a bougé : le document est toujours finalisé, pas envoyé.
    assert client.get(f"/api/v1/documents-reglementaires/{document['id']}").json()["statut"] == "finalise"


def test_un_nouveau_controle_leve_le_blocage(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    _controle(client, personne.id, REFUS)
    _controle(client, personne.id, REPONSES)
    document = _document_finalise(client, personne.id, monkeypatch)
    r = client.post(f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer")
    assert r.status_code == 200, r.text
