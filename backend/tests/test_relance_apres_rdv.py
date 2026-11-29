"""Relance d'APRÈS-rendez-vous, proposée au CGP.

Le trou bouché : les dix autres types de mails précèdent tous
un rendez-vous. Le prospect vu en R1 et resté muet ne recevait plus rien, et
aucun écran ne le signalait.

Proposée, jamais automatique : le mail parle d'un échange que le conseiller
seul a vécu. L'envoi ne fait que poser le mail dans la file avec une
échéance immédiate, comme la relance de pièces.
"""

import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.emails import EmailProgramme
from app.services.horloge import aujourdhui_paris
from app.services.relance_apres_rdv import SEUIL_JOURS
from tests.factories import make_prospect_avec_opportunite


def _prospect_vu(
    session: SessionSql, *, il_y_a: int, email: str | None = "vu@exemple.fr"
):
    """Un prospect dont le rendez-vous a été tenu il y a `il_y_a` jours, et
    dont aucune suite n'est planifiée : le cas exact de la relance."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=None
    )
    personne.email = email
    tenu_le = aujourdhui_paris() - timedelta(days=il_y_a)
    session.add(
        RendezVous(
            opportunite_id=opportunite.id,
            type="strategie",
            date_prevue=tenu_le,
            date_realisee=tenu_le,
            statut="honore",
        )
    )
    session.flush()
    return personne, opportunite


def _etat(client: TestClient, personne_id) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/relance-apres-rdv")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _lignes(session: SessionSql, personne_id) -> list[EmailProgramme]:
    return list(
        session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne_id,
                EmailProgramme.type == "relance_apres_rdv",
            )
        ).scalars()
    )


class TestProposition:
    def test_proposee_apres_le_seuil(self, client, session):
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS)

        etat = _etat(client, personne.id)

        assert etat["proposee"] is True
        assert etat["jours"] == SEUIL_JOURS
        assert etat["destinataire"] == "vu@exemple.fr"
        assert "Suite à notre rendez-vous" in etat["sujet"]
        # Règle : le corps ne raconte rien du dossier.
        assert "rendez-vous" in etat["corps"]
        assert etat["rendez_vous_id"] is not None

    def test_pas_proposee_avant_le_seuil(self, client, session):
        """Le client a le droit de revenir de lui-même. Relancer le
        lendemain d'un entretien est une faute commerciale, pas un service."""
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS - 1)

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_si_un_rendez_vous_est_planifie(self, client, session):
        """LE CAS QUI COMPTE : un prospect dont le prochain rendez-vous est
        déjà au calendrier n'est pas en suspens, il est suivi. Sans cette
        garde, l'outil proposerait de relancer quelqu'un qu'on voit jeudi."""
        personne, opportunite = _prospect_vu(session, il_y_a=SEUIL_JOURS + 5)
        session.add(
            RendezVous(
                opportunite_id=opportunite.id,
                type="strategie",
                date_prevue=aujourdhui_paris() + timedelta(days=4),
                statut="planifie",
            )
        )
        session.flush()

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_sans_email(self, client, session):
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS + 1, email=None)

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_hors_pipe(self, client, session):
        """Un prospect perdu ne se relance pas : même doctrine que la relance de pièces."""
        personne, opportunite = _prospect_vu(session, il_y_a=SEUIL_JOURS + 1)
        opportunite.statut = "perdue"
        session.flush()

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_sans_rendez_vous_honore(self, client, session):
        """Un prospect qu'on n'a jamais vu n'a rien à relancer : c'est le
        travail du pipe, pas celui d'une relance d'après-rendez-vous."""
        personne, _ = make_prospect_avec_opportunite(
            session, etape="r0", date_prochain_rdv=None
        )
        personne.email = "jamais.vu@exemple.fr"
        session.flush()

        assert _etat(client, personne.id)["proposee"] is False


class TestEnvoi:
    def test_envoi_pose_la_ligne_dans_la_file(self, client, session):
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS)

        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi"
        )

        assert reponse.status_code == 201, reponse.text
        lignes = _lignes(session, personne.id)
        assert len(lignes) == 1
        assert lignes[0].statut == "en_attente"
        assert lignes[0].destinataire == "vu@exemple.fr"
        # Attachée au rendez-vous : c'est ce qui porte l'idempotence.
        assert lignes[0].rendez_vous_id is not None
        # Rien n'est parti : le déclencheur prendra la ligne échue.
        assert lignes[0].envoye_le is None

    def test_second_clic_ne_pose_pas_de_doublon(self, client, session):
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS)

        premier = client.post(
            f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi"
        )
        second = client.post(
            f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi"
        )

        assert premier.status_code == 201
        assert second.status_code == 201, second.text
        assert premier.json()["id"] == second.json()["id"]
        assert len(_lignes(session, personne.id)) == 1

    def test_la_proposition_retombe_apres_envoi(self, client, session):
        """Un CGP qui rouvre la fiche trois jours plus tard ne doit pas se
        voir reproposer ce qu'il a déjà envoyé."""
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS)
        client.post(f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi")

        assert _etat(client, personne.id)["proposee"] is False

    def test_le_rendez_vous_suivant_rouvre_une_proposition(
        self, client, session
    ):
        """L'idempotence porte sur LE rendez-vous, pas sur la personne : un
        second entretien resté sans suite se relance à son tour."""
        personne, opportunite = _prospect_vu(session, il_y_a=SEUIL_JOURS + 10)
        client.post(f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi")
        assert _etat(client, personne.id)["proposee"] is False

        tenu_le = aujourdhui_paris() - timedelta(days=SEUIL_JOURS)
        session.add(
            RendezVous(
                opportunite_id=opportunite.id,
                type="strategie",
                date_prevue=tenu_le,
                date_realisee=tenu_le,
                statut="honore",
            )
        )
        session.flush()

        assert _etat(client, personne.id)["proposee"] is True
        client.post(f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi")
        assert len(_lignes(session, personne.id)) == 2

    def test_envoi_refuse_quand_la_relance_n_est_pas_proposee(
        self, client, session
    ):
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS - 1)

        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi"
        )

        assert reponse.status_code == 409, reponse.text
        assert reponse.json()["erreur"]["code"] == "relance_non_proposee"


class TestPerimetre:
    def test_personne_hors_perimetre_404(self, client, session):
        reponse = client.get(
            f"/api/v1/personnes/{uuid.uuid4()}/relance-apres-rdv"
        )
        assert reponse.status_code == 404


class TestCycleDeVie:
    """La relance posée s'éteint dès qu'elle n'a plus d'objet. Elle
    n'est jamais programmée à l'avance, donc ce qui meurt ici est toujours un
    mail que le CGP vient de demander avant de changer d'avis."""

    def test_une_avancee_annule_la_relance_en_attente(self, client, session):
        """Le prospect n'est plus en suspens : un rendez-vous est reposé au
        calendrier, et le mail dirait « je reste à votre disposition »."""
        personne, opportunite = _prospect_vu(session, il_y_a=SEUIL_JOURS)
        from tests.factories import make_conformite_cochee

        # R1 est la dernière étape : le prospect avance de R0 vers R1.
        opportunite.etape = "r0"
        session.flush()
        make_conformite_cochee(session, opportunite)
        client.post(f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi")
        assert _lignes(session, personne.id)[0].statut == "en_attente"

        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/etape",
            json={
                "etape_cible": "r1",
                "date_rdv": (aujourdhui_paris() + timedelta(days=6)).isoformat(),
            },
        )
        assert reponse.status_code == 200, reponse.text

        session.expire_all()
        assert _lignes(session, personne.id)[0].statut == "annule"

    def test_une_perte_annule_la_relance_en_attente(self, client, session):
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS)
        client.post(f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi")

        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/perte",
            json={
                "motif": "pas_interesse",
                "issue": "definitive",
                "commentaire": "Ne donne plus suite.",
            },
        )
        assert reponse.status_code == 204, reponse.text

        session.expire_all()
        assert _lignes(session, personne.id)[0].statut == "annule"

    def test_une_ligne_deja_envoyee_n_est_jamais_touchee(self, client, session):
        """Doctrine : un mail parti ne se rattrape pas."""
        personne, _ = _prospect_vu(session, il_y_a=SEUIL_JOURS)
        client.post(f"/api/v1/personnes/{personne.id}/relance-apres-rdv/envoi")
        ligne = _lignes(session, personne.id)[0]
        ligne.statut = "envoye"
        session.flush()

        client.patch(
            f"/api/v1/prospects/{personne.id}/perte",
            json={
                "motif": "pas_interesse",
                "issue": "definitive",
                "commentaire": "Ne donne plus suite.",
            },
        )

        session.expire_all()
        assert _lignes(session, personne.id)[0].statut == "envoye"
