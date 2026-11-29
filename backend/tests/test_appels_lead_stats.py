"""Tuiles de l'onglet Leads et promotion du lead lues et
écrites par le journal d'appels."""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import AppelLead
from app.models.organisation import Cabinet
from tests.socle import ID_CABINET_DEV
from app.services.horloge import aujourdhui_paris
from tests.conftest import signer_jeton
from tests.factories import (
    ID_UTILISATEUR_DEV,
    make_appel_lead,
    make_lead,
    make_utilisateur,
)

DEMAIN = aujourdhui_paris() + timedelta(days=1)


def _appels(session: SessionSql, lead) -> list[AppelLead]:
    session.expire_all()
    return list(
        session.execute(
            sa.select(AppelLead).where(AppelLead.personne_id == lead.id)
        ).scalars()
    )


def test_tuiles_comptent_les_appels(client: TestClient, session: SessionSql) -> None:
    lead_a = make_lead(session, nom="Petit")
    lead_b = make_lead(session, nom="Moreau")
    make_appel_lead(session, lead_a, "pas_de_reponse")
    make_appel_lead(session, lead_a, "rdv", date_prevue=datetime.now(timezone.utc))
    make_appel_lead(session, lead_b, "messagerie")
    corps = client.get("/api/v1/crm/stats/prospection").json()
    assert corps["appeles"] == 3
    assert corps["decroches"] == 1
    assert corps["rdv_pris"] == 1
    assert corps["taux_decroche_pct"] == 33
    assert corps["taux_rdv_pct"] == 100


def test_tuiles_periode_sur_appele_le(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    make_appel_lead(
        session, lead, "rdv", appele_le=datetime(2026, 10, 5, 10, tzinfo=timezone.utc)
    )
    fenetre = "date_debut=2026-11-01&date_fin=2026-11-30"
    for base in ("cohorte", "activite"):
        corps = client.get(f"/api/v1/crm/stats/prospection?{fenetre}&base={base}").json()
        assert corps["appeles"] == 0
        assert corps["decroches"] == 0
        assert corps["rdv_pris"] == 0
    dedans = client.get(
        "/api/v1/crm/stats/prospection?date_debut=2026-10-01&date_fin=2026-10-31"
        "&base=activite"
    ).json()
    assert dedans["appeles"] == 1


def _promouvoir(client: TestClient, lead, heure: str | None = "10:00"):
    return client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={"date_rdv": DEMAIN.isoformat(), "heure_rdv": heure, "etape": "r_moins_1"},
    )


def test_promotion_ecrit_un_appel_rdv(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, statut_lead="injoignable")
    make_appel_lead(session, lead, "pas_de_reponse")
    reponse = _promouvoir(client, lead)
    assert reponse.status_code == 200
    appels = sorted(_appels(session, lead), key=lambda a: a.appele_le)
    assert [a.resultat for a in appels] == ["pas_de_reponse", "rdv"]
    assert appels[-1].auteur_id == ID_UTILISATEUR_DEV
    assert appels[-1].date_prevue is not None
    session.refresh(lead)
    assert lead.statut == "prospect"
    assert lead.statut_lead == "rdv_pris"


def test_promotion_sans_heure_ni_doublon_sur_date_du_jour(
    client: TestClient, session: SessionSql
) -> None:
    """Un RDV d'aujourd'hui à une heure déjà passée ne fait pas échouer la
    conversion (le journal refuse les dates passées)."""
    lead = make_lead(session)
    reponse = client.post(
        f"/api/v1/leads/{lead.id}/promotion",
        json={
            "date_rdv": (aujourdhui_paris() - timedelta(days=3)).isoformat(),
            "heure_rdv": None,
            "etape": "r_moins_1",
        },
    )
    assert reponse.status_code == 200
    assert [a.resultat for a in _appels(session, lead)] == ["rdv"]


def test_promotion_sans_doublon_rdv(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, statut_lead="rdv_pris")
    make_appel_lead(session, lead, "rdv", date_prevue=datetime.now(timezone.utc))
    reponse = _promouvoir(client, lead)
    assert reponse.status_code == 200
    assert len(_appels(session, lead)) == 1


def test_promotion_lead_bloque_409(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, statut_lead="opposition", archive=True)
    make_appel_lead(session, lead, "opposition")
    reponse = _promouvoir(client, lead)
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "lead_bloque"
    session.refresh(lead)
    assert lead.statut == "lead"


def test_tuiles_attribuent_l_appel_a_son_auteur(
    client: TestClient, session: SessionSql
) -> None:
    """Un appel compte pour le CGP qui l'a passé,
    même sur le lead d'un confrère, et même après la promotion du lead."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    karim = make_utilisateur(session, cabinet=cabinet, prenom="Karim", nom="BENALI")
    sophie = make_utilisateur(session, cabinet=cabinet, prenom="Sophie", nom="DUBOIS")
    lead = make_lead(session, conseiller_id=sophie.id)
    make_appel_lead(session, lead, "rdv", auteur_id=karim.id)
    lead.statut = "prospect"
    lead.statut_lead = None
    session.flush()
    url = "/api/v1/crm/stats/prospection"
    assert client.get(f"{url}?conseiller_id={karim.id}").json()["rdv_pris"] == 1
    assert client.get(f"{url}?conseiller_id={sophie.id}").json()["appeles"] == 0
    assert client.get(f"{url}?cabinet_id={ID_CABINET_DEV}").json()["appeles"] == 1


def test_tuiles_conseiller_borne_ses_seuls_appels(
    client: TestClient, session: SessionSql
) -> None:
    """Un conseiller borné ne compte que SES appels : l'appel d'un confrère sur
    un lead sans conseiller, pourtant dans son périmètre, n'entre pas dans ses
    tuiles."""
    cabinet = session.get(Cabinet, ID_CABINET_DEV)
    karim = make_utilisateur(session, cabinet=cabinet, prenom="Karim", nom="BENALI")
    sophie = make_utilisateur(session, cabinet=cabinet, prenom="Sophie", nom="DUBOIS")
    libre = make_lead(session, conseiller_id=None)
    make_appel_lead(session, libre, "rdv", auteur_id=sophie.id)
    sien = make_lead(session, conseiller_id=karim.id)
    make_appel_lead(session, sien, "a_relancer", auteur_id=karim.id)
    client.headers["Authorization"] = f"Bearer {signer_jeton(karim.id)}"
    corps = client.get("/api/v1/crm/stats/prospection").json()
    assert corps["appeles"] == 1
    assert corps["decroches"] == 1
    assert corps["rdv_pris"] == 0
