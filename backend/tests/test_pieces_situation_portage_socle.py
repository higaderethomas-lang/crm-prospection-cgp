"""Pièces attendues selon la situation du client : défaut selon le statut
professionnel et la nature de la personne, avis d'impôt tenant lieu de
justificatif de domicile, pièce d'identité qui expire. Roster fictif : Pascal LAMBERT,
Jacques BOYER, Hervé MARCHAND, Serge
CLEMENT, Bellerive Gestion (société)."""

import uuid
from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.emails import EmailProgramme
from app.models.reglementaire import PieceDossier
from app.services import conformite_pieces, emails_programmes, relances_pieces
from app.services.horloge import aujourdhui_paris
from app.services.lecture_pieces import _code_postal_de, _emission_de_l_avis
from app.services.pieces_depot import situation_salariee
from tests.factories import (
    make_fiche_patrimoniale,
    make_personne,
    make_prospect_avec_opportunite,
    make_rendez_vous,
)


def _piece(session, personne, type_piece, lecture=None, televerse_le=None) -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne.id, type="autre", type_piece=type_piece,
        nom_fichier=f"{type_piece}.pdf", chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10, mime="application/pdf", lecture_json=lecture,
    )
    if televerse_le is not None:
        piece.televerse_le = televerse_le
    session.add(piece)
    session.flush()
    return piece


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






# --- Avis d'impôt tenant lieu de justificatif de domicile ------------------


def test_avis_de_l_annee_au_meme_code_postal_tient_lieu_de_justificatif(session: SessionSql):
    jour = aujourdhui_paris()
    meme = make_personne(session, nom="LAMBERT", prenom="Pascal", statut="client")
    ailleurs = make_personne(session, nom="BOYER", prenom="Jacques", statut="client")
    for personne in (meme, ailleurs):
        personne.code_postal = "69002"
    lecture = {"code_postal": "69002", "date_document": (jour - timedelta(days=100)).isoformat()}
    _piece(session, meme, "avis_imposition", lecture)
    _piece(session, ailleurs, "avis_imposition", {**lecture, "code_postal": "75008"})

    assert "justificatif_domicile" not in _attendues(session, meme)
    assert "justificatif_domicile" in _attendues(session, ailleurs)


def test_avis_trop_vieux_ou_societe_ne_tient_lieu_de_rien():
    jour = date(2026, 11, 7)
    lecture = {"code_postal": "69002", "date_document": "2025-11-07"}
    assert conformite_pieces.avis_tient_lieu_de_domicile(lecture, "69002", "physique", jour)
    assert not conformite_pieces.avis_tient_lieu_de_domicile(lecture, "69002", "morale", jour)
    # Plus d'un an : ce n'est plus l'avis de l'année.
    assert not conformite_pieces.avis_tient_lieu_de_domicile(
        {**lecture, "date_document": "2025-11-06"}, "69002", "physique", jour
    )
    assert not conformite_pieces.avis_tient_lieu_de_domicile(lecture, None, "physique", jour)
    assert not conformite_pieces.avis_tient_lieu_de_domicile(None, "69002", "physique", jour)


def test_la_lecture_de_l_avis_porte_code_postal_et_emission():
    assert _code_postal_de("12 place Bellecour 69002 LYON") == "69002"
    assert _code_postal_de("12 place Bellecour") is None
    assert _emission_de_l_avis("2025-08-01", 2024) == date(2025, 8, 1)
    # Sans date d'établissement lue : jamais avant le 1er janvier N+1.
    assert _emission_de_l_avis(None, 2024) == date(2025, 1, 1)
    assert _emission_de_l_avis(None, None) is None


# --- Pièce d'identité qui expire --------------------------------------------


def test_cni_qui_expire_dans_20_jours_est_attendue_au_portail(session: SessionSql):
    """À 30 jours de son expiration, la pièce d'identité redevient
    attendue ; une pièce plus récente l'éteint, même non lue."""
    jour = aujourdhui_paris()
    expire = make_personne(session, nom="LAMBERT", prenom="Pascal", statut="client")
    lointaine = make_personne(session, nom="BOYER", prenom="Jacques", statut="client")
    renouvelee = make_personne(session, nom="MARCHAND", prenom="Hervé", statut="client")
    avant = datetime.now(timezone.utc) - timedelta(days=400)
    proche = {"date_expiration": (jour + timedelta(days=20)).isoformat()}
    _piece(session, expire, "piece_identite", proche, avant)
    _piece(session, lointaine, "piece_identite",
           {"date_expiration": (jour + timedelta(days=60)).isoformat()}, avant)
    _piece(session, renouvelee, "piece_identite", proche, avant)
    _piece(session, renouvelee, "piece_identite", None, avant + timedelta(days=300))

    assert "piece_identite" in _attendues(session, expire)
    assert "piece_identite" not in _attendues(session, lointaine)
    assert "piece_identite" not in _attendues(session, renouvelee)


def test_une_cni_expiree_de_longue_date_est_attendue(session: SessionSql):
    jour = aujourdhui_paris()
    personne = make_personne(session, nom="CLEMENT", prenom="Serge", statut="client")
    _piece(session, personne, "piece_identite",
           {"date_expiration": (jour - timedelta(days=400)).isoformat()},
           datetime.now(timezone.utc) - timedelta(days=2000))

    assert "piece_identite" in _attendues(session, personne)
