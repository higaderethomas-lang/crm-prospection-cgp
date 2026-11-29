"""La décision LCB-FT retenue se lit à UNE source, pour tous les documents.

Le PDF du contrôle porte le niveau retenu par le conseiller,
son motif et son engagement. Le bilan patrimonial, lui, rappelait toujours le
seul calcul (« Vigilance renforcée » pour un « Refus d'accompagnement
proposé » retenu, motivé, engagé), parce qu'il conclut par un autre chemin.
Ces tests tiennent les deux documents et l'écran sur la même lecture.
"""

from datetime import datetime, timezone

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import QuestionnaireEnvoi
from app.services.rapports import donnees_bilan
from tests.factories import make_cabinet, make_personne, make_utilisateur

INSTANT = datetime(2026, 10, 19, 10, 0, tzinfo=timezone.utc)


def _controle_retenu(session: SessionSql):
    cabinet = make_cabinet(session, nom="Cabinet Mallet")
    conseiller = make_utilisateur(session, cabinet, nom="Boyer", prenom="Jacques")
    personne = make_personne(
        session, cabinet_id=cabinet.id, nom="Mallet", prenom="Bertrand"
    )
    envoi = QuestionnaireEnvoi(
        personne_id=personne.id,
        famille="client",
        modele="lcbft_client",
        demande_le=INSTANT,
        valide_le=INSTANT,
        reponses={"ppe": "oui_client"},
        score={"niveau": "renforcee", "couperets": [], "visio_requise": True},
        valide_par=conseiller.id,
        engagement_le=INSTANT,
        niveau_retenu="refus_propose",
        retenu_motif="Origine des fonds non justifiée",
    )
    session.add(envoi)
    session.flush()
    return personne, envoi


def test_le_bilan_remis_au_client_ne_dit_rien_du_controle_lcbft(
    session: SessionSql, utilisateur_dev
) -> None:
    """Le bilan imprimait un bloc
    « Contrôle LCB-FT client · Vigilance normale · Engagé par ». Le bilan se
    remet au client et se signe par lui ; lui dire son niveau de vigilance
    (renforcée, refus proposé) est une divulgation. Le contrôle reste dans
    son propre document, interne, que le PDF ci-dessous tient."""
    from app.services.rapports import bilan

    personne, _ = _controle_retenu(session)
    donnees = donnees_bilan.rassembler(session, utilisateur_dev, personne)
    html = bilan.construire_html(donnees)
    # « seuil de vigilance » d'une concentration reste : c'est un autre mot.
    for trace in (
        "LCB-FT", "Niveau de vigilance", "Vigilance renforcée",
        "Refus d'accompagnement", "Origine des fonds non justifiée",
    ):
        assert trace not in html, trace


