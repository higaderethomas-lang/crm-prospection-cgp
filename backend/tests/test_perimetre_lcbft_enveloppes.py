"""Cloisonnement des routeurs LCB-FT et enveloppes de signature.

Une garde `personne_du_perimetre` cassée exprès (requête non bornée) doit
faire rougir un test de ces deux routeurs. Leurs
lectures par personne doivent rendre le même 404 qu'une personne inconnue
quand le dossier est d'un autre cabinet (pas d'oracle d'existence).
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_cabinet, make_lead

ROUTES = [
    "/api/v1/personnes/{id}/lcbft",
    "/api/v1/personnes/{id}/enveloppes-signature",
    "/api/v1/personnes/{id}/enveloppes-signature/candidats",
]


@pytest.mark.parametrize("route", ROUTES, ids=["lcbft", "enveloppes", "candidats"])
def test_dossier_d_un_autre_cabinet_404(
    client: TestClient, session: SessionSql, route: str
) -> None:
    autre = make_cabinet(session)
    personne = make_lead(session, cabinet_id=autre.id)
    reponse = client.get(route.format(id=personne.id))
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


@pytest.mark.parametrize("route", ROUTES, ids=["lcbft", "enveloppes", "candidats"])
def test_personne_inconnue_meme_404(client: TestClient, route: str) -> None:
    reponse = client.get(route.format(id=uuid.uuid4()))
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


@pytest.mark.parametrize("route", ROUTES, ids=["lcbft", "enveloppes", "candidats"])
def test_dossier_du_perimetre_lisible(
    client: TestClient, session: SessionSql, route: str
) -> None:
    """Le témoin : sans lui, un 404 partout passerait pour un cloisonnement."""
    personne = make_lead(session)
    assert client.get(route.format(id=personne.id)).status_code == 200
