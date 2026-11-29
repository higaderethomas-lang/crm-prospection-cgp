"""Pièces attendues selon la situation du client : défaut selon le statut
professionnel et la nature de la personne. Roster fictif : Pascal LAMBERT,
Jacques BOYER, Hervé MARCHAND, Serge
CLEMENT, Bellerive Gestion (société)."""

from datetime import timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.emails import EmailProgramme
from app.services import emails_programmes, relances_pieces
from app.services.horloge import aujourdhui_paris
from app.services.pieces_depot import situation_salariee
from tests.factories import (
    make_fiche_patrimoniale,
    make_prospect_avec_opportunite,
    make_rendez_vous,
)


def _attendues(session, personne) -> list[str]:
    return [p.id for p in relances_pieces.attendues_manquantes(session, personne.id)]


def _statut(session, personne, statut_pro: str) -> None:
    make_fiche_patrimoniale(session, personne, {"personne1": {"statutPro": statut_pro}})


# --- Pièces selon la situation ----------------------------------------------


def test_situation_salariee_lue_dans_la_fiche():
    def fiche(statut):
        return {"personne1": {"statutPro": statut}}

    assert situation_salariee(fiche("Salarié(e)")) is True
    assert situation_salariee(fiche("Fonctionnaire")) is True
    for statut in ("Retraité(e)", "TNS", "Profession libérale", "Demandeur d'emploi", "Sans activité"):
        assert situation_salariee(fiche(statut)) is False
    assert situation_salariee(fiche("Dirigeant(e) de société")) is None
    assert situation_salariee(fiche("")) is None
    assert situation_salariee({}) is None
    assert situation_salariee(None) is None


def test_retraite_sans_bulletin_salarie_avec(session: SessionSql):
    retraite, _ = make_prospect_avec_opportunite(session, etape="r0", nom="MARCHAND", prenom="Hervé")
    salarie, _ = make_prospect_avec_opportunite(session, etape="r0", nom="CLEMENT", prenom="Serge")
    _statut(session, retraite, "Retraité(e)")
    _statut(session, salarie, "Salarié(e)")

    assert _attendues(session, retraite) == ["piece_identite", "avis_imposition"]
    assert _attendues(session, salarie) == ["piece_identite", "avis_imposition", "bulletin_salaire"]


def test_le_choix_du_cgp_reste_prioritaire(session: SessionSql):
    retraite, _ = make_prospect_avec_opportunite(session, etape="r0", nom="MARCHAND", prenom="Hervé")
    _statut(session, retraite, "Retraité(e)")
    retraite.pieces_demandees = ["bulletin_salaire"]
    session.flush()
    assert _attendues(session, retraite) == ["bulletin_salaire"]


def test_societe_avec_kbis_statuts_et_beneficiaires(session: SessionSql):
    societe, _ = make_prospect_avec_opportunite(
        session, etape="r1", nom="Bellerive Gestion", prenom=""
    )
    societe.nature = "morale"
    session.flush()
    attendues = _attendues(session, societe)
    assert {"kbis", "statuts_societe", "beneficiaires_effectifs"} <= set(attendues)
    assert not {"avis_imposition", "bulletin_salaire", "justificatif_domicile"} & set(attendues)


def test_la_suggestion_du_cgp_suit_la_situation(client: TestClient, session: SessionSql):
    retraite, _ = make_prospect_avec_opportunite(session, etape="r0", nom="MARCHAND", prenom="Hervé")
    _statut(session, retraite, "Retraité(e)")
    session.commit()
    corps = client.get(f"/api/v1/personnes/{retraite.id}/pieces-demandees").json()
    assert corps["personnalise"] is False
    assert "bulletin_salaire" not in corps["pieces"]


def test_le_mail_r0_d_un_retraite_ne_demande_pas_de_fiche_de_paie(session: SessionSql):
    retraite, opportunite = make_prospect_avec_opportunite(
        session, etape="r0", nom="MARCHAND", prenom="Hervé"
    )
    salarie, opportunite_s = make_prospect_avec_opportunite(
        session, etape="r0", nom="CLEMENT", prenom="Serge"
    )
    _statut(session, retraite, "Retraité(e)")
    _statut(session, salarie, "Salarié(e)")
    for personne, opp in ((retraite, opportunite), (salarie, opportunite_s)):
        rdv = make_rendez_vous(session, opp, date_prevue=aujourdhui_paris() + timedelta(days=10))
        emails_programmes.programmer_mails_avancee(
            session, personne, rdv, "r0", personne.conseiller_id
        )
    session.flush()

    def confirmation(personne) -> str:
        return session.execute(
            sa.select(EmailProgramme.corps).where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "confirmation_rdv",
            )
        ).scalar_one()

    assert "fiche de paie" not in confirmation(retraite)
    assert "Dernier avis d'impôt" in confirmation(retraite)
    assert "Dernière fiche de paie de décembre" in confirmation(salarie)




