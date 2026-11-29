"""Un filtre d'équipe hors périmètre rend 404.

Le responsable de réseau qui ouvrait `?reseau=` d'un autre réseau lisait 200
et des zéros sur les stats, le kanban et les listes : rien ne fuyait, mais un
CRM vide ne se distinguait pas d'un réseau sans activité. La convention
(hors périmètre : 404) vaut désormais pour `cabinet_id` et `reseau_id` sur
toutes les routes de la barre d'équipe.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.auth import utilisateur_courant
from app.main import app
from app.models.organisation import Cabinet, Reseau, Utilisateur
from tests.factories import make_cabinet, make_reseau, make_utilisateur

ROUTES = [
    "/api/v1/leads",
    "/api/v1/crm/stats/prospection",
    "/api/v1/prospects",
]


@pytest.fixture
def responsable(session: SessionSql) -> Utilisateur:
    return make_utilisateur(
        session, role_global="responsable_reseau", nom="GAILLARD", prenom="Elodie"
    )


@pytest.fixture
def son_reseau(session: SessionSql, responsable: Utilisateur) -> Reseau:
    reseau = make_reseau(session, responsable_id=responsable.id)
    make_cabinet(session, reseau)
    return reseau


@pytest.fixture
def autre_reseau(session: SessionSql) -> Reseau:
    return make_reseau(session)


@pytest.fixture
def autre_cabinet(session: SessionSql, autre_reseau: Reseau) -> Cabinet:
    return make_cabinet(session, autre_reseau)


@pytest.fixture
def client_responsable(
    client: TestClient, responsable: Utilisateur, son_reseau: Reseau
) -> Iterator[TestClient]:
    app.dependency_overrides[utilisateur_courant] = lambda: responsable
    yield client
    del app.dependency_overrides[utilisateur_courant]


@pytest.mark.parametrize("route", ROUTES)
def test_un_reseau_hors_perimetre_rend_404(
    client_responsable: TestClient, autre_reseau: Reseau, route: str
) -> None:
    reponse = client_responsable.get(route, params={"reseau_id": str(autre_reseau.id)})
    assert reponse.status_code == 404, reponse.text
    assert reponse.json()["erreur"]["code"] == "introuvable"


@pytest.mark.parametrize("route", ROUTES)
def test_un_cabinet_hors_perimetre_rend_404(
    client_responsable: TestClient, autre_cabinet: Cabinet, route: str
) -> None:
    reponse = client_responsable.get(route, params={"cabinet_id": str(autre_cabinet.id)})
    assert reponse.status_code == 404, reponse.text


@pytest.mark.parametrize("route", ROUTES)
def test_son_propre_reseau_reste_servi(
    client_responsable: TestClient, son_reseau: Reseau, route: str
) -> None:
    reponse = client_responsable.get(route, params={"reseau_id": str(son_reseau.id)})
    assert reponse.status_code == 200, reponse.text


@pytest.mark.parametrize("route", ROUTES)
def test_son_reseau_sans_cabinet_rend_des_zeros_pas_404(
    session: SessionSql,
    client_responsable: TestClient,
    responsable: Utilisateur,
    route: str,
) -> None:
    """`GET /referentiel/reseaux` offre exprès à son
    responsable un réseau sans cabinet ; le choisir dans la barre rendait 404.
    Le périmètre de la barre est celui du référentiel."""
    vide = make_reseau(session, responsable_id=responsable.id)
    offerts = client_responsable.get("/api/v1/referentiel/reseaux").json()["elements"]
    assert str(vide.id) in {r["id"] for r in offerts}
    reponse = client_responsable.get(route, params={"reseau_id": str(vide.id)})
    assert reponse.status_code == 200, reponse.text
