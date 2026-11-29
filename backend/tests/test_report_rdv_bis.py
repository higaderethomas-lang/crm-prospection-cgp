"""« Reporter » sur un rendez-vous planifié de la fiche. Le CGP choisit une
nouvelle date ; un nouveau rendez-vous de la même étape naît, nommé « R1 bis » (un
second report : « R1 ter »), l'ancien passe `reporte` et reste visible, une ligne
s'écrit au journal, l'événement Google suit (`agenda_opportunite.deplacer`, le
geste du déplacement). L'étape du pipe ne bouge pas."""
from datetime import timedelta

import sqlalchemy as sa

from app.models.activite import Interaction, RendezVous
from app.routers import prospects
from app.routers.prospects import nom_du_report
from app.services.horloge import aujourdhui_paris
from tests.factories import make_cabinet, make_prospect_avec_opportunite, make_rendez_vous

DEMAIN = aujourdhui_paris() + timedelta(days=1)


def _r1_planifie(session):
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=DEMAIN, nom="Lambert", prenom="Pascal"
    )
    rdv = make_rendez_vous(session, opportunite, type="strategie", date_prevue=DEMAIN)
    return personne, opportunite, rdv


def _lignes(session, opportunite_id) -> list[RendezVous]:
    return list(session.scalars(
        sa.select(RendezVous).where(RendezVous.opportunite_id == opportunite_id)
        .order_by(RendezVous.date_prevue)
    ))


def test_le_nom_du_report_suit_le_rang() -> None:
    assert nom_du_report(None, "R1") == "R1 bis"
    assert nom_du_report("R1 bis", "R1") == "R1 ter"
    assert nom_du_report("R1 ter", "R1") == "R1 quater"
    assert nom_du_report("Point retraite", "R1") == "Point retraite bis"
    assert nom_du_report("R1 decies", "R1") == "R1 decies"
    assert len(nom_du_report("x" * 120, "R1")) == 120


def test_reporter_depuis_la_fiche_cree_le_bis_et_garde_l_ancien(client, session, monkeypatch) -> None:
    deplacements = []
    monkeypatch.setattr(
        prospects.agenda_opportunite, "deplacer",
        lambda _s, opp, jour, heure: deplacements.append((opp.id, jour, heure)),
    )
    personne, opportunite, rdv = _r1_planifie(session)
    nouvelle = DEMAIN + timedelta(days=7)
    reponse = client.post(
        f"/api/v1/rendez-vous/{rdv.id}/report",
        json={"date_rdv": nouvelle.isoformat(), "heure_rdv": "14:30"},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["titre"] == "R1 bis"
    assert corps["type"] == "strategie"
    assert corps["statut"] == "planifie"
    assert corps["date_prevue"] == nouvelle.isoformat()

    session.expire_all()
    assert [(r.statut, r.titre) for r in _lignes(session, opportunite.id)] == [
        ("reporte", None), ("planifie", "R1 bis"),
    ]
    # L'étape ne bouge pas, la date du prochain rendez-vous suit.
    assert opportunite.etape == "r1"
    assert opportunite.date_prochain_rdv == nouvelle
    # L'agenda Google suit, par le même geste que le report du pipe.
    assert len(deplacements) == 1
    assert deplacements[0][0] == opportunite.id and deplacements[0][1] == nouvelle

    # Second report : « R1 ter ».
    encore = nouvelle + timedelta(days=7)
    reponse = client.post(
        f"/api/v1/rendez-vous/{corps['id']}/report", json={"date_rdv": encore.isoformat()}
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["titre"] == "R1 ter"
    session.expire_all()
    assert [r.statut for r in _lignes(session, opportunite.id)] == ["reporte", "reporte", "planifie"]


def test_le_report_s_ecrit_au_journal(client, session) -> None:
    personne, _, rdv = _r1_planifie(session)
    nouvelle = DEMAIN + timedelta(days=3)
    assert client.post(
        f"/api/v1/rendez-vous/{rdv.id}/report", json={"date_rdv": nouvelle.isoformat()}
    ).status_code == 200
    textes = list(session.scalars(
        sa.select(Interaction.texte).where(Interaction.personne_id == personne.id)
    ))
    assert textes == [
        f"Rendez-vous R1 du {DEMAIN:%d/%m/%Y} reporté au {nouvelle:%d/%m/%Y} (R1 bis)."
    ]
    journal = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"]
    assert any("reporté au" in e["libelle"] for e in journal)


def test_le_report_du_pipe_nomme_aussi_le_bis(client, session) -> None:
    personne, opportunite, _ = _r1_planifie(session)
    assert client.post(
        f"/api/v1/prospects/{personne.id}/rdv/report",
        json={"date_rdv": (DEMAIN + timedelta(days=2)).isoformat()},
    ).status_code == 200
    session.expire_all()
    assert [r.titre for r in _lignes(session, opportunite.id)] == [None, "R1 bis"]


def test_seul_le_prochain_rendez_vous_d_etape_se_reporte(client, session) -> None:
    _, opportunite, rdv = _r1_planifie(session)
    appel = make_rendez_vous(session, opportunite, type="appel", date_prevue=DEMAIN)
    deja = make_rendez_vous(
        session, opportunite, type="bilan_patrimonial",
        date_prevue=aujourdhui_paris() - timedelta(days=10), statut="honore",
    )
    for cible in (appel, deja):
        reponse = client.post(
            f"/api/v1/rendez-vous/{cible.id}/report",
            json={"date_rdv": (DEMAIN + timedelta(days=1)).isoformat()},
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "rdv_non_reportable"
    passee = client.post(
        f"/api/v1/rendez-vous/{rdv.id}/report",
        json={"date_rdv": (aujourdhui_paris() - timedelta(days=1)).isoformat()},
    )
    assert passee.status_code == 409
    assert passee.json()["erreur"]["code"] == "date_passee"


def test_la_planifiee_laissee_par_un_recul_ne_se_reporte_pas(client, session) -> None:
    """Le recul R1 vers R0 laisse le R1 planifié derrière lui : ce n'est pas la
    ligne qu'un déplacement viserait, le report la refuse."""
    personne, _, r1 = _r1_planifie(session)
    recul = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": (DEMAIN + timedelta(days=3)).isoformat()},
    )
    assert recul.status_code == 200, recul.text
    reponse = client.post(
        f"/api/v1/rendez-vous/{r1.id}/report",
        json={"date_rdv": (DEMAIN + timedelta(days=5)).isoformat()},
    )
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "rdv_non_reportable"


def test_hors_perimetre_404(client, session) -> None:
    autre = make_cabinet(session)
    _, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", cabinet_id=autre.id, conseiller_id=None
    )
    rdv = make_rendez_vous(session, opportunite, type="strategie", date_prevue=DEMAIN)
    reponse = client.post(
        f"/api/v1/rendez-vous/{rdv.id}/report", json={"date_rdv": DEMAIN.isoformat()}
    )
    assert reponse.status_code == 404
