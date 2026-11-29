"""Journal d'appels des leads (migration 0212) : écriture,
annulation, blocage, lecture, champs entreprise."""

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import (
    make_appel_lead,
    make_cabinet,
    make_lead,
    make_prospect_avec_opportunite,
)

DEMAIN = datetime.now(timezone.utc) + timedelta(days=1)
# Relatif à aujourd'hui : une date en dur finirait par être passée.
PREVUE = (datetime.now(timezone.utc) + timedelta(days=10)).date()


def _poster(client: TestClient, lead, **corps):
    return client.post(f"/api/v1/leads/{lead.id}/appels", json=corps)


def test_pas_de_reponse_pose_injoignable(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = _poster(client, lead, resultat="pas_de_reponse")
    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["statut_lead"] == "injoignable"
    assert corps["dernier_appel"]["resultat"] == "pas_de_reponse"
    assert corps["statut_lead_depuis"] is not None
    assert corps["opposition"] is False


def test_relance_exige_date_et_commentaire(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = _poster(client, lead, resultat="a_relancer")
    assert reponse.status_code == 422
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "champs_invalides"
    assert "date_prevue" in erreur["details"]
    assert "commentaire" in erreur["details"]


def test_relance_pose_date_relance(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = _poster(
        client,
        lead,
        resultat="a_relancer",
        date_prevue=f"{PREVUE.isoformat()}T09:00:00Z",
        commentaire="Rappeler après les fêtes",
    )
    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["statut_lead"] == "a_rappeler"
    assert corps["date_relance"] == PREVUE.isoformat()


def test_date_prevue_naive_refusee(client: TestClient, session: SessionSql) -> None:
    """Une date sans fuseau est ambigue : 422, jamais interpretee."""
    lead = make_lead(session)
    naive = (datetime.now() + timedelta(days=3)).replace(tzinfo=None)
    reponse = _poster(
        client, lead, resultat="rdv", date_prevue=naive.isoformat(timespec="seconds")
    )
    assert reponse.status_code == 422


def test_date_prevue_passee_refusee(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    hier = datetime.now(timezone.utc) - timedelta(days=2)
    reponse = _poster(client, lead, resultat="rdv", date_prevue=hier.isoformat())
    assert reponse.status_code == 422
    assert "date_prevue" in reponse.json()["erreur"]["details"]


def test_rdv_pose_rdv_pris(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = _poster(client, lead, resultat="rdv", date_prevue=DEMAIN.isoformat())
    assert reponse.status_code == 201
    assert reponse.json()["statut_lead"] == "rdv_pris"
    assert reponse.json()["date_relance"] is None


def test_pas_interesse_exige_commentaire(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = _poster(client, lead, resultat="pas_interesse", commentaire="  ")
    assert reponse.status_code == 422
    assert "commentaire" in reponse.json()["erreur"]["details"]


def test_hors_cible_archive_et_annuler_desarchive(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    _poster(client, lead, resultat="pas_de_reponse")
    reponse = _poster(client, lead, resultat="hors_cible")
    assert reponse.json()["archive"] is True
    assert reponse.json()["statut_lead"] == "hors_cible"

    annule = client.delete(f"/api/v1/leads/{lead.id}/appels/dernier")
    assert annule.status_code == 200
    assert annule.json()["archive"] is False
    assert annule.json()["statut_lead"] == "injoignable"


def test_annuler_seul_appel_revient_nouveau(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    _poster(
        client,
        lead,
        resultat="a_relancer",
        date_prevue=DEMAIN.isoformat(),
        commentaire="Plus tard",
    )
    annule = client.delete(f"/api/v1/leads/{lead.id}/appels/dernier")
    assert annule.status_code == 200
    corps = annule.json()
    assert corps["statut_lead"] == "nouveau"
    assert corps["date_relance"] is None
    assert corps["dernier_appel"] is None
    assert corps["statut_lead_depuis"] is None


def test_annuler_sans_appel_404(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.delete(f"/api/v1/leads/{lead.id}/appels/dernier")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_double_appel_annuler_un(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    _poster(client, lead, resultat="pas_de_reponse")
    _poster(client, lead, resultat="pas_de_reponse")
    annule = client.delete(f"/api/v1/leads/{lead.id}/appels/dernier")
    assert annule.json()["statut_lead"] == "injoignable"
    liste = client.get(f"/api/v1/leads/{lead.id}/appels").json()
    assert len(liste["elements"]) == 1


def test_pas_interesse_bloque_deux_mois(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    lead = make_lead(session, statut_lead="pas_interesse")
    make_appel_lead(
        session,
        lead,
        "pas_interesse",
        appele_le=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
        commentaire="Pas le moment",
    )
    monkeypatch.setattr(
        "app.services.appels_lead.aujourdhui_paris", lambda *a: date(2026, 11, 29)
    )
    reponse = _poster(client, lead, resultat="pas_de_reponse")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "lead_bloque"
    assert "30/11/2026" in reponse.json()["erreur"]["message"]
    fiche = client.get("/api/v1/leads").json()["elements"][0]
    assert fiche["bloque_jusqu_au"] == "2026-11-30"

    monkeypatch.setattr(
        "app.services.appels_lead.aujourdhui_paris", lambda *a: date(2026, 11, 30)
    )
    reponse = _poster(client, lead, resultat="pas_de_reponse")
    assert reponse.status_code == 201
    assert reponse.json()["bloque_jusqu_au"] is None


def test_opposition_bloque_definitivement(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session)
    reponse = _poster(client, lead, resultat="opposition")
    assert reponse.status_code == 201
    assert reponse.json()["opposition"] is True
    assert reponse.json()["archive"] is True

    reponse = _poster(client, lead, resultat="pas_de_reponse")
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "lead_bloque"

    patch = client.patch(f"/api/v1/leads/{lead.id}", json={"statut_lead": "nouveau"})
    assert patch.status_code == 409
    assert patch.json()["erreur"]["code"] == "lead_bloque"


def test_appels_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, cabinet_id=make_cabinet(session).id)
    assert client.get(f"/api/v1/leads/{lead.id}/appels").status_code == 404
    assert _poster(client, lead, resultat="pas_de_reponse").status_code == 404
    assert client.delete(f"/api/v1/leads/{lead.id}/appels/dernier").status_code == 404


def test_appels_sur_un_prospect_404(client: TestClient, session: SessionSql) -> None:
    prospect, _ = make_prospect_avec_opportunite(session)
    assert client.get(f"/api/v1/leads/{prospect.id}/appels").status_code == 404
    assert _poster(client, prospect, resultat="pas_de_reponse").status_code == 404


def test_get_appels_ordre_et_auteur(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    _poster(client, lead, resultat="messagerie")
    _poster(client, lead, resultat="faux_numero")
    elements = client.get(f"/api/v1/leads/{lead.id}/appels").json()["elements"]
    assert [e["resultat"] for e in elements] == ["faux_numero", "messagerie"]
    assert all(e["auteur_nom"] for e in elements)
    assert all(e["decroche"] is False for e in elements)


def test_liste_porte_le_dernier_appel_sans_doublon(
    client: TestClient, session: SessionSql
) -> None:
    un = make_lead(session, nom="Un")
    make_lead(session, nom="Deux")
    _poster(client, un, resultat="messagerie")
    _poster(client, un, resultat="pas_de_reponse", commentaire="Occupé")
    corps = client.get("/api/v1/leads").json()
    assert corps["total"] == 2
    par_nom = {e["nom"]: e for e in corps["elements"]}
    assert par_nom["UN"]["dernier_appel"]["resultat"] == "pas_de_reponse"
    assert par_nom["UN"]["dernier_appel"]["commentaire"] == "Occupé"
    assert par_nom["DEUX"]["dernier_appel"] is None


def test_patch_champs_entreprise(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session)
    reponse = client.patch(
        f"/api/v1/leads/{lead.id}",
        json={
            "profil_lead": "salarie",
            "entreprise_ville": "Nancy",
            "entreprise_ca": 4200000,
        },
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["profil_lead"] == "salarie"
    assert corps["entreprise_ville"] == "Nancy"
    assert corps["entreprise_ca"] == 4200000


def test_opposition_toujours_enregistrable_meme_bloque(
    client: TestClient, session: SessionSql
) -> None:
    lead = make_lead(session, statut_lead="pas_interesse")
    make_appel_lead(
        session,
        lead,
        "pas_interesse",
        appele_le=datetime.now(timezone.utc) - timedelta(days=10),
        commentaire="Pas le moment",
    )
    assert _poster(client, lead, resultat="pas_de_reponse").status_code == 409
    reponse = _poster(client, lead, resultat="opposition")
    assert reponse.status_code == 201
    assert reponse.json()["statut_lead"] == "opposition"
    assert reponse.json()["archive"] is True


def test_ecritures_du_journal_verrouillent_le_lead(
    client: TestClient, session: SessionSql
) -> None:
    """POST et DELETE chargent le lead `FOR UPDATE` : deux annulations
    rapides se rangent l'une derriere l'autre (une seule supprime un appel)."""
    import sqlalchemy as sa

    lead = make_lead(session)
    requetes: list[str] = []

    def _ecouter(conn, cursor, statement, *args):
        requetes.append(statement)

    moteur = session.get_bind().engine
    sa.event.listen(moteur, "before_cursor_execute", _ecouter)
    try:
        assert _poster(client, lead, resultat="pas_de_reponse").status_code == 201
        verrous_post = [r for r in requetes if "FOR UPDATE" in r]
        requetes.clear()
        assert client.delete(f"/api/v1/leads/{lead.id}/appels/dernier").status_code == 200
        verrous_delete = [r for r in requetes if "FOR UPDATE" in r]
    finally:
        sa.event.remove(moteur, "before_cursor_execute", _ecouter)
    assert verrous_post and verrous_delete
