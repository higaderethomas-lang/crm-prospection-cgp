"""Relance de pièces PROPOSÉE au CGP.

À J+3 sans aucun dépôt, la fiche propose un mail de relance que le CGP
envoie d'un clic. Proposée, jamais envoyée seule : le geste est humain, et
l'envoi ne fait que poser le mail dans la file existante avec une
échéance immédiate.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.depot import LienDepot
from app.models.emails import EmailProgramme
from app.models.reglementaire import PieceDossier
from app.routers import depot
from app.routers.depot import GardeParIp
from app.services.relance_proposee import SEUIL_JOURS
from tests.factories import (
    make_personne,
    make_prospect_avec_opportunite,
)

PDF = b"%PDF-1.4 relance proposee"


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


def _generer(client: TestClient, personne_id) -> str:
    reponse = client.post(f"/api/v1/personnes/{personne_id}/lien-depot")
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["jeton"]


def _vieillir_lien(session: SessionSql, personne_id, jours: int) -> datetime:
    """Recule la naissance du lien vivant de `jours` jours : le seuil de
    la proposition se mesure depuis elle."""
    lien = session.execute(
        sa.select(LienDepot)
        .where(
            LienDepot.personne_id == personne_id,
            LienDepot.revoque_le.is_(None),
        )
        .order_by(LienDepot.cree_le.desc())
        .limit(1)
    ).scalar_one()
    lien.cree_le = datetime.now(timezone.utc) - timedelta(days=jours)
    session.flush()
    return lien.cree_le


def _vieillir_relance_manuelle(
    session: SessionSql, personne_id, jours: int
) -> None:
    """Recule l'envoi de la relance manuelle : c'est son échéance, et elle
    seule, qui dit à quel lien elle appartient."""
    session.execute(
        sa.update(EmailProgramme)
        .where(
            EmailProgramme.personne_id == personne_id,
            EmailProgramme.type == "relance_pieces_manuelle",
        )
        .values(envoyer_le=datetime.now(timezone.utc) - timedelta(days=jours))
    )
    session.flush()


def _poser_piece(
    session: SessionSql, personne_id, type_piece: str = "piece_identite",
    televerse_le: datetime | None = None,
) -> None:
    piece = PieceDossier(
        personne_id=personne_id,
        type="autre",
        type_piece=type_piece,
        nom_fichier=f"{type_piece}.pdf",
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10,
        mime="application/pdf",
    )
    if televerse_le is not None:
        piece.televerse_le = televerse_le
    session.add(piece)
    session.flush()


def _etat(client: TestClient, personne_id) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/relance-proposee")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _envoyer(client: TestClient, personne_id):
    return client.post(
        f"/api/v1/personnes/{personne_id}/relance-proposee/envoi"
    )


def _manuelles(session: SessionSql, personne_id, statut=None):
    requete = sa.select(EmailProgramme).where(
        EmailProgramme.personne_id == personne_id,
        EmailProgramme.type == "relance_pieces_manuelle",
    )
    if statut is not None:
        requete = requete.where(EmailProgramme.statut == statut)
    return session.execute(requete).scalars().all()


def _automatiques(session: SessionSql, personne_id, statut=None):
    requete = sa.select(EmailProgramme).where(
        EmailProgramme.personne_id == personne_id,
        EmailProgramme.type == "relance_pieces",
    )
    if statut is not None:
        requete = requete.where(EmailProgramme.statut == statut)
    return session.execute(requete).scalars().all()


class TestCalcul:
    def test_proposee_a_j3_sans_aucune_piece(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)

        etat = _etat(client, personne.id)
        assert etat["proposee"] is True
        assert etat["jours"] == SEUIL_JOURS
        assert etat["destinataire"] == personne.email
        # Le mail est celui de la relance automatique, mot pour mot : même sujet, même
        # phrase générique, le lien vivant.
        assert etat["sujet"] == "Les pièces de votre dossier"
        assert f"/depot/{jeton}" in etat["corps"]
        assert "personnel" in etat["corps"]
        assert personne.prenom in etat["corps"]

    def test_pas_proposee_avant_le_seuil(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Lien créé il y a deux jours : le client n'a pas encore eu le
        temps, rien ne se propose."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS - 1)

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_le_jour_meme(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        assert _etat(client, personne.id)["proposee"] is False

    def test_une_piece_deposee_depuis_le_lien_eteint_la_proposition(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Le déclencheur est le SILENCE du client sur ce lien : une pièce
        arrivée depuis sa naissance suffit, même si le dossier reste
        incomplet."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        _poser_piece(session, personne.id)

        assert _etat(client, personne.id)["proposee"] is False

    def test_une_piece_anterieure_au_lien_ne_l_eteint_pas(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Une pièce déjà au dossier AVANT le lien ne dit rien du silence
        du client : la proposition tient (des pièces restent attendues)."""
        personne = make_personne(session)
        _generer(client, personne.id)
        cree_le = _vieillir_lien(session, personne.id, SEUIL_JOURS)
        _poser_piece(
            session, personne.id, televerse_le=cree_le - timedelta(days=1)
        )

        assert _etat(client, personne.id)["proposee"] is True

    def test_dossier_complet_rien_a_relancer(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Même doctrine que la relance automatique : on ne relance jamais une pièce que le
        portail ne montre pas."""
        personne = make_personne(session)
        _generer(client, personne.id)
        cree_le = _vieillir_lien(session, personne.id, SEUIL_JOURS)
        for type_piece in (
            "piece_identite", "justificatif_domicile", "releve_bancaire", "rib",
        ):
            _poser_piece(
                session, personne.id, type_piece,
                televerse_le=cree_le - timedelta(days=1),
            )

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_sans_email(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        personne.email = None
        session.flush()

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_sans_lien_vivant(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert (
            client.delete(f"/api/v1/personnes/{personne.id}/lien-depot").status_code
            == 204
        )

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_hors_pipe(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Prospect perdu : il ne se fait pas relancer pour ses pièces
        (même doctrine que les relances automatiques)."""
        personne, _ = make_prospect_avec_opportunite(session, etape="r0")
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/perte",
            json={
                "motif": "pas_interesse",
                "issue": "definitive",
                "commentaire": "Sans suite.",
            },
        )
        assert reponse.status_code == 204, reponse.text

        assert _etat(client, personne.id)["proposee"] is False

    def test_pas_proposee_si_archive(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        personne.archive = True
        session.flush()

        assert _etat(client, personne.id)["proposee"] is False

    def test_personne_hors_perimetre_est_introuvable(
        self, client: TestClient, session: SessionSql
    ) -> None:
        from tests.factories import make_cabinet

        autre = make_personne(session, cabinet_id=make_cabinet(session).id)
        assert (
            client.get(
                f"/api/v1/personnes/{autre.id}/relance-proposee"
            ).status_code
            == 404
        )
        assert _envoyer(client, autre.id).status_code == 404


class TestEnvoi:
    def test_l_envoi_pose_le_mail_dans_la_file(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)

        avant = datetime.now(timezone.utc)
        reponse = _envoyer(client, personne.id)
        assert reponse.status_code == 201, reponse.text
        corps_reponse = reponse.json()
        assert corps_reponse["destinataire"] == personne.email

        lignes = _manuelles(session, personne.id)
        assert len(lignes) == 1
        ligne = lignes[0]
        assert str(ligne.id) == corps_reponse["id"]
        assert ligne.statut == "en_attente"
        assert ligne.destinataire == personne.email
        assert ligne.sujet == "Les pièces de votre dossier"
        assert f"/depot/{jeton}" in ligne.corps
        # Échéance immédiate : le déclencheur la prend au passage suivant.
        assert avant <= ligne.envoyer_le <= datetime.now(timezone.utc)

    def test_l_envoi_prolonge_le_lien(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """La relance manuelle est un usage du lien,
        elle repousse son échéance de 30 jours (`lien_depot.prolonger`),
        sinon le client cliquerait sur un lien mort le lendemain d'une
        relance posée en fin de vie du lien."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        lien = session.execute(
            sa.select(LienDepot).where(LienDepot.personne_id == personne.id)
        ).scalar_one()
        lien.expire_le = datetime.now(timezone.utc) + timedelta(days=29)
        session.flush()
        avant = lien.expire_le

        assert _envoyer(client, personne.id).status_code == 201
        assert lien.expire_le > avant
        assert lien.expire_le >= datetime.now(timezone.utc) + timedelta(days=29)

    def test_l_envoi_est_idempotent(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Deux clics = un mail : le second retrouve la ligne du même lien
        et la rend telle quelle."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)

        premier = _envoyer(client, personne.id)
        second = _envoyer(client, personne.id)
        assert premier.status_code == 201, premier.text
        assert second.status_code == 201, second.text
        assert second.json()["id"] == premier.json()["id"]
        assert len(_manuelles(session, personne.id)) == 1

    def test_la_proposition_disparait_apres_envoi(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert _etat(client, personne.id)["proposee"] is True

        assert _envoyer(client, personne.id).status_code == 201
        assert _etat(client, personne.id)["proposee"] is False

    def test_un_lien_neuf_repropose(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """La proposition est attachée AU LIEN : le Renouveler explicite
        rouvre le droit d'en proposer une, passé le seuil. Scénario
        rejoué dans le temps : relance envoyée il y a dix jours, lien
        renouvelé il y a trois."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert _envoyer(client, personne.id).status_code == 201
        _vieillir_relance_manuelle(session, personne.id, 10)

        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/lien-depot",
            params={"renouveler": "true"},
        )
        assert reponse.status_code == 201, reponse.text
        _vieillir_lien(session, personne.id, SEUIL_JOURS)

        assert _etat(client, personne.id)["proposee"] is True

    def test_envoi_refuse_quand_la_relance_n_est_pas_proposee(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Le clic arrive après un dépôt : 409, aucune ligne posée."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        _poser_piece(session, personne.id)

        reponse = _envoyer(client, personne.id)
        assert reponse.status_code == 409, reponse.text
        assert reponse.json()["erreur"]["code"] == "relance_non_proposee"
        assert _manuelles(session, personne.id) == []

    def test_la_revocation_annule_la_relance_pas_encore_partie(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Son corps promet une URL qui ne s'ouvre plus (même doctrine que
        les relances automatiques)."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert _envoyer(client, personne.id).status_code == 201

        assert (
            client.delete(f"/api/v1/personnes/{personne.id}/lien-depot").status_code
            == 204
        )
        assert _manuelles(session, personne.id, statut="en_attente") == []
        assert len(_manuelles(session, personne.id, statut="annule")) == 1


class TestArticulationAvecLAutomatique:
    """J+3 proposée, J+7 automatique. L'envoi
    manuel annule la J+7 encore en attente, jamais une ligne déjà partie."""

    def test_l_envoi_manuel_annule_la_j7_en_attente(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert len(_automatiques(session, personne.id, statut="en_attente")) == 1

        assert _envoyer(client, personne.id).status_code == 201

        assert _automatiques(session, personne.id, statut="en_attente") == []
        assert len(_automatiques(session, personne.id, statut="annule")) == 1

    def test_une_j7_deja_partie_n_est_pas_touchee(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Une ligne `envoye` ne se rattrape jamais :
        l'envoi manuel part quand même, c'est le choix du CGP."""
        personne = make_personne(session)
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        automatique = _automatiques(session, personne.id)[0]
        automatique.statut = "envoye"
        session.flush()

        assert _envoyer(client, personne.id).status_code == 201

        session.refresh(automatique)
        assert automatique.statut == "envoye"
        assert len(_manuelles(session, personne.id)) == 1

    def test_le_filet_a_l_envoi_couvre_aussi_la_relance_manuelle(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Le dossier se complète entre le clic et le passage du cron : la
        ligne échue s'annule au lieu de partir (filet étendu)."""
        from app.envoyer_emails import envoyer_emails_dus
        from app.services.emails import NonBranche

        personne = make_personne(session)
        _generer(client, personne.id)
        cree_le = _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert _envoyer(client, personne.id).status_code == 201
        for type_piece in (
            "piece_identite", "justificatif_domicile", "releve_bancaire", "rib",
        ):
            _poser_piece(
                session, personne.id, type_piece,
                televerse_le=cree_le - timedelta(days=1),
            )

        bilan = envoyer_emails_dus(session, NonBranche())
        assert bilan["annules"] == 1
        assert _manuelles(session, personne.id, statut="en_attente") == []

    def test_la_sortie_du_pipe_annule_la_relance_manuelle_en_attente(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne, _ = make_prospect_avec_opportunite(session, etape="r0")
        _generer(client, personne.id)
        _vieillir_lien(session, personne.id, SEUIL_JOURS)
        assert _envoyer(client, personne.id).status_code == 201

        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/perte",
            json={
                "motif": "pas_interesse",
                "issue": "definitive",
                "commentaire": "Sans suite.",
            },
        )
        assert reponse.status_code == 204, reponse.text
        assert _manuelles(session, personne.id, statut="en_attente") == []
