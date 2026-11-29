"""Tests de la recherche globale du CRM (palette de commande)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_cabinet, make_lead, make_personne, make_prospect_avec_opportunite


def test_recherche_par_nom(client: TestClient, session: SessionSql) -> None:
    make_lead(session, nom="Chevalier", prenom="Anne")
    make_lead(session, nom="Dupont", prenom="Marc")
    corps = client.get("/api/v1/crm/recherche?q=cheval").json()
    assert len(corps["elements"]) == 1
    assert corps["elements"][0]["nom"] == "CHEVALIER"
    assert corps["elements"][0]["statut"] == "lead"


def test_recherche_par_telephone(client: TestClient, session: SessionSql) -> None:
    make_lead(session, nom="Petit", telephone="06 10 20 30 40")
    corps = client.get("/api/v1/crm/recherche?q=10 20 30").json()
    assert len(corps["elements"]) == 1
    assert corps["elements"][0]["nom"] == "PETIT"


def test_recherche_vide_sans_requete(client: TestClient, session: SessionSql) -> None:
    make_lead(session, nom="Petit")
    assert client.get("/api/v1/crm/recherche").json()["elements"] == []
    assert client.get("/api/v1/crm/recherche?q=").json()["elements"] == []


def test_recherche_terme_trop_long_400(client: TestClient) -> None:
    """`q` est borné : un terme de recherche n'a jamais
    200 caractères et un ILIKE sans borne se promène dans la base."""
    reponse = client.get("/api/v1/crm/recherche", params={"q": "a" * 201})
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "parametre_invalide"


def test_recherche_limite_20(client: TestClient, session: SessionSql) -> None:
    for i in range(25):
        make_lead(session, nom=f"Martin{i}")
    corps = client.get("/api/v1/crm/recherche?q=martin").json()
    assert len(corps["elements"]) == 20


def test_recherche_tous_statuts(client: TestClient, session: SessionSql) -> None:
    make_lead(session, nom="Chevalier")
    make_prospect_avec_opportunite(session, nom="Chevalet")
    corps = client.get("/api/v1/crm/recherche?q=cheval").json()
    assert {e["statut"] for e in corps["elements"]} == {"lead", "prospect"}


def test_recherche_hors_perimetre(client: TestClient, session: SessionSql) -> None:
    autre_cabinet = make_cabinet(session)
    make_personne(session, cabinet_id=autre_cabinet.id, nom="Invisible")
    corps = client.get("/api/v1/crm/recherche?q=invisible").json()
    assert corps["elements"] == []
