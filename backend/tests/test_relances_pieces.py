"""Relances automatiques de pièces : programmées à la création du lien
(J+7 à 9h Paris, palier unique),
annulées quand elles n'ont plus d'objet (requises complètes, lien mort,
sortie du pipe)."""

import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.emails import EmailProgramme
from app.models.reglementaire import PieceDossier
from app.routers import depot
from app.routers.depot import GardeParIp
from app.services.relances_pieces import PALIERS_RELANCE_JOURS
from app.services.horloge import aujourdhui_paris
from tests.test_depot_public import _pdf
from tests.factories import (
    make_conformite_cochee,
    make_personne,
    make_prospect_avec_opportunite,
)

PARIS = ZoneInfo("Europe/Paris")
# Un PDF qui s'ouvre : le portail refuse un PDF sans structure.
PDF = _pdf(
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
)


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


def _relances(session: SessionSql, personne_id, statut=None):
    requete = sa.select(EmailProgramme).where(
        EmailProgramme.personne_id == personne_id,
        EmailProgramme.type == "relance_pieces",
    )
    if statut is not None:
        requete = requete.where(EmailProgramme.statut == statut)
    return session.execute(requete.order_by(EmailProgramme.envoyer_le)).scalars().all()


def _generer(client: TestClient, personne_id) -> str:
    reponse = client.post(f"/api/v1/personnes/{personne_id}/lien-depot")
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["jeton"]


def _poser_piece(session: SessionSql, personne_id, type_piece: str) -> None:
    session.add(
        PieceDossier(
            personne_id=personne_id,
            type="autre",
            type_piece=type_piece,
            nom_fichier=f"{type_piece}.pdf",
            chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
            taille_octets=10,
            mime="application/pdf",
        )
    )
    session.flush()


class TestProgrammation:
    def test_generer_programme_la_relance_j7_a_9h_paris(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        relances = _relances(session, personne.id, statut="en_attente")
        assert len(relances) == 1
        for relance, palier in zip(relances, PALIERS_RELANCE_JOURS):
            echu = relance.envoyer_le.astimezone(PARIS)
            assert echu.date() == (aujourdhui_paris() + timedelta(days=palier))
            assert (echu.hour, echu.minute) == (9, 0)
            assert relance.destinataire == personne.email
            assert relance.sujet == "Les pièces de votre dossier"
            # Le corps porte le lien clair, et ne raconte rien du dossier.
            assert f"/depot/{jeton}" in relance.corps
            assert "personnel" in relance.corps

    def test_la_relance_signe_le_cgp_expediteur(
        self, client: TestClient, session: SessionSql, utilisateur_dev
    ) -> None:
        """Signature commune des mails : la relance
        part de la boîte du CGP, elle signe comme lui."""
        utilisateur_dev.telephone = "06 00 00 00 00"
        session.flush()
        personne = make_personne(session)
        _generer(client, personne.id)
        relance = _relances(session, personne.id, statut="en_attente")[0]
        assert "Conseiller en gestion de patrimoine" in relance.corps
        assert "06 00 00 00 00" in relance.corps

    def test_sans_email_aucune_relance(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        personne.email = None
        session.flush()
        _generer(client, personne.id)
        assert _relances(session, personne.id) == []

    def test_requises_deja_completes_aucune_relance(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Rien à relancer : les requises sont déjà au dossier (rib
        compris)."""
        personne = make_personne(session)
        for type_piece in (
            "piece_identite", "justificatif_domicile", "releve_bancaire", "rib",
        ):
            _poser_piece(session, personne.id, type_piece)
        _generer(client, personne.id)
        assert _relances(session, personne.id) == []

    def test_reobtenir_ne_repousse_jamais_les_relances(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Programmées à la PREMIÈRE création seulement :
        réobtenir le lien vivant ne touche ni les lignes ni
        les échéances."""
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        avant = [
            (r.id, r.envoyer_le)
            for r in _relances(session, personne.id, statut="en_attente")
        ]
        assert _generer(client, personne.id) == jeton
        apres = [
            (r.id, r.envoyer_le)
            for r in _relances(session, personne.id, statut="en_attente")
        ]
        assert apres == avant

    def test_renouveler_conserve_les_echeances_et_reecrit_les_corps(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Le Renouveler explicite remplace le lien : les relances
        gardent leurs échéances (jamais repoussées), seuls les corps
        changent d'URL."""
        personne = make_personne(session)
        ancien = _generer(client, personne.id)
        avant = [
            (r.id, r.envoyer_le)
            for r in _relances(session, personne.id, statut="en_attente")
        ]
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/lien-depot",
            params={"renouveler": "true"},
        )
        assert reponse.status_code == 201, reponse.text
        nouveau = reponse.json()["jeton"]
        assert nouveau != ancien
        vivantes = _relances(session, personne.id, statut="en_attente")
        assert [(r.id, r.envoyer_le) for r in vivantes] == avant
        assert all(f"/depot/{nouveau}" in r.corps for r in vivantes)
        assert all(f"/depot/{ancien}" not in r.corps for r in vivantes)
        assert _relances(session, personne.id, statut="annule") == []

    def test_l_avancee_d_etape_programme_aussi_les_relances(
        self, client: TestClient, session: SessionSql
    ) -> None:
        # Avancée vers r0 : la confirmation r0 porte le lien, on y lit le jeton
        # attendu dans les relances.
        personne, _ = make_prospect_avec_opportunite(session, etape="r_moins_1")
        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/etape",
            json={
                "etape_cible": "r0",
                "date_rdv": (aujourdhui_paris() + timedelta(days=10)).isoformat(),
            },
        )
        assert reponse.status_code == 200, reponse.text
        relances = _relances(session, personne.id, statut="en_attente")
        assert len(relances) == 1
        # Le même lien que la confirmation : celui du dernier mail.
        confirmation = session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "confirmation_rdv",
            )
        ).scalar_one()
        jeton = confirmation.corps.split("/depot/", 1)[1].split("\n", 1)[0]
        assert all(f"/depot/{jeton}" in r.corps for r in relances)

    def test_l_avancee_reutilise_le_lien_et_ne_repousse_pas_les_relances(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Un lien vivant existe déjà : l'avancée compose ses mails avec
        lui et les relances ne bougent pas d'une ligne (pas de churn de
        relances à chaque avancée). Le lien naît au r0 (population par
        étape : un lien créé en R-1 ne programme rien, rien n'y est attendu)."""
        personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")
        make_conformite_cochee(session, opportunite)
        jeton = _generer(client, personne.id)
        avant = [
            (r.id, r.envoyer_le)
            for r in _relances(session, personne.id, statut="en_attente")
        ]
        assert len(avant) == 1
        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/etape",
            json={
                "etape_cible": "r1",
                "date_rdv": (aujourdhui_paris() + timedelta(days=10)).isoformat(),
            },
        )
        assert reponse.status_code == 200, reponse.text
        apres = [
            (r.id, r.envoyer_le)
            for r in _relances(session, personne.id, statut="en_attente")
        ]
        assert apres == avant
        # Le rappel de veille porte toujours le lien (le corps R1, lui,
        # n'en promet pas) : c'est lui qui prouve que
        # l'avancée a composé avec le lien vivant.
        rappel = session.execute(
            sa.select(EmailProgramme).where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "rappel_veille",
                EmailProgramme.statut == "en_attente",
            )
        ).scalar_one()
        assert f"/depot/{jeton}" in rappel.corps


class TestPopulationParEtape:
    """La population des relances est celle du PORTAIL
    (union des étapes atteintes pour un pipe en cours), plus jamais
    les 4 requises seules : on ne relance pas une pièce que le portail ne
    montre pas. Sans pipe en cours : les requises, comme avant."""

    def test_lien_d_un_prospect_r_moins_1_aucune_relance(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """R-1 n'apporte aucune pièce : le portail ne montre rien,
        rien n'est programmé."""
        personne, _ = make_prospect_avec_opportunite(session, etape="r_moins_1")
        _generer(client, personne.id)
        assert _relances(session, personne.id) == []

    def test_filet_annule_quand_le_portail_n_attend_plus_rien(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Prospect r0 qui a déposé les 3 pièces du r0 : le portail ne
        montre plus rien, la relance échue s'annule au filet, même si des
        requises hors étapes (justificatif, relevés, RIB) manquent
        encore."""
        from datetime import datetime, timezone

        from app.envoyer_emails import envoyer_emails_dus
        from app.services.emails import NonBranche

        personne, _ = make_prospect_avec_opportunite(session, etape="r0")
        _generer(client, personne.id)
        assert len(_relances(session, personne.id, statut="en_attente")) == 1
        for type_piece in ("avis_imposition", "bulletin_salaire", "piece_identite"):
            _poser_piece(session, personne.id, type_piece)
        session.execute(
            sa.update(EmailProgramme)
            .where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "relance_pieces",
            )
            .values(envoyer_le=datetime.now(timezone.utc) - timedelta(hours=1))
        )
        session.flush()
        bilan = envoyer_emails_dus(session, NonBranche())
        assert bilan["annules"] == 1
        assert _relances(session, personne.id, statut="en_attente") == []

    def test_client_hors_pipe_garde_le_regime_des_requises(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Sans pipe en cours (client, lead) : les REQUISES font toujours
        la population, comportement inchangé."""
        personne = make_personne(session, statut="client")
        _generer(client, personne.id)
        assert len(_relances(session, personne.id, statut="en_attente")) == 1


class TestAnnulation:
    def test_le_depot_de_la_derniere_requise_annule(
        self, client: TestClient, client_anonyme: TestClient,
        session: SessionSql, monkeypatch,
    ) -> None:
        stockage: dict[str, bytes] = {}
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.enregistrer_piece",
            lambda piece_id, contenu, mime, extension: stockage.update(
                {str(piece_id): contenu}
            ),
        )
        personne = make_personne(session)
        _poser_piece(session, personne.id, "piece_identite")
        jeton = _generer(client, personne.id)
        assert len(_relances(session, personne.id, statut="en_attente")) == 1
        reponse = client_anonyme.post(
            f"/api/v1/depot/{jeton}/pieces",
            data={"type_piece": "justificatif_domicile"},
            files={"file": ("releve.pdf", PDF, "application/pdf")},
        )
        assert reponse.status_code == 201, reponse.text
        assert _relances(session, personne.id, statut="en_attente") == []

    def test_un_depot_qui_ne_complete_pas_laisse_les_relances(
        self, client: TestClient, client_anonyme: TestClient,
        session: SessionSql, monkeypatch,
    ) -> None:
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.enregistrer_piece",
            lambda *args: None,
        )
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        assert (
            client_anonyme.post(
                f"/api/v1/depot/{jeton}/pieces",
                data={"type_piece": "piece_identite"},
                files={"file": ("cni.pdf", PDF, "application/pdf")},
            ).status_code
            == 201
        )
        assert len(_relances(session, personne.id, statut="en_attente")) == 1

    def test_un_depot_qui_ne_complete_pas_recule_la_relance_de_sept_jours(
        self, client: TestClient, client_anonyme: TestClient,
        session: SessionSql, monkeypatch,
    ) -> None:
        """Répit après un dépôt : la
        relance automatique qui tombait le lendemain d'un envoi partiel
        recule à J+7 du dépôt, 9h Europe/Paris ; elle n'est ni annulée ni
        avancée."""
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.enregistrer_piece",
            lambda *args: None,
        )
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        [relance] = _relances(session, personne.id, statut="en_attente")
        relance.envoyer_le = relance.envoyer_le - timedelta(days=6)
        session.flush()
        assert (
            client_anonyme.post(
                f"/api/v1/depot/{jeton}/pieces",
                data={"type_piece": "piece_identite"},
                files={"file": ("cni.pdf", PDF, "application/pdf")},
            ).status_code
            == 201
        )
        session.expire_all()
        [relance] = _relances(session, personne.id, statut="en_attente")
        paris = relance.envoyer_le.astimezone(ZoneInfo("Europe/Paris"))
        assert paris.date() == aujourdhui_paris() + timedelta(days=7)
        assert (paris.hour, paris.minute) == (9, 0)

    def test_le_repit_ne_rapproche_jamais_une_relance_plus_lointaine(
        self, client: TestClient, client_anonyme: TestClient,
        session: SessionSql, monkeypatch,
    ) -> None:
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.enregistrer_piece",
            lambda *args: None,
        )
        personne = make_personne(session)
        jeton = _generer(client, personne.id)
        [relance] = _relances(session, personne.id, statut="en_attente")
        relance.envoyer_le = relance.envoyer_le + timedelta(days=20)
        session.flush()
        avant = relance.envoyer_le
        client_anonyme.post(
            f"/api/v1/depot/{jeton}/pieces",
            data={"type_piece": "piece_identite"},
            files={"file": ("cni.pdf", PDF, "application/pdf")},
        )
        session.expire_all()
        [relance] = _relances(session, personne.id, statut="en_attente")
        assert relance.envoyer_le == avant

    def test_le_typage_cgp_de_la_derniere_requise_annule(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        monkeypatch.setattr(
            "app.routers.fiche_personne.stockage_documents.enregistrer_piece",
            lambda *args: None,
        )
        personne = make_personne(session, statut="client")
        for type_piece in ("piece_identite", "justificatif_domicile", "rib"):
            _poser_piece(session, personne.id, type_piece)
        _generer(client, personne.id)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/pieces",
            data={"type": "autre", "type_piece": "releve_bancaire"},
            files={"fichier": ("releve.pdf", PDF, "application/pdf")},
        )
        assert reponse.status_code == 201, reponse.text
        assert _relances(session, personne.id, statut="en_attente") == []

    def test_la_revocation_annule(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        assert (
            client.delete(f"/api/v1/personnes/{personne.id}/lien-depot").status_code
            == 204
        )
        assert _relances(session, personne.id, statut="en_attente") == []

    def test_la_perte_du_prospect_annule(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Un prospect sorti du pipe ne se fait pas relancer
        pour ses pièces."""
        personne, _ = make_prospect_avec_opportunite(session, etape="r0")
        _generer(client, personne.id)
        reponse = client.patch(
            f"/api/v1/prospects/{personne.id}/perte",
            json={
                "motif": "pas_interesse",
                "issue": "definitive",
                "commentaire": "Sans suite.",
            },
        )
        assert reponse.status_code == 204, reponse.text
        assert _relances(session, personne.id, statut="en_attente") == []


class TestFiletALEnvoi:
    """Le déclencheur re-vérifie au moment T : une relance échue sur un dossier
    redevenu complet ne part pas, elle s'annule. Ceinture-bretelles : les
    événements de complétion annulent déjà, ce filet couvre un chemin futur
    oublié."""

    def test_une_relance_echue_sur_dossier_complet_s_annule(
        self, client: TestClient, session: SessionSql
    ) -> None:
        from datetime import datetime, timedelta, timezone

        from app.envoyer_emails import envoyer_emails_dus
        from app.services.emails import NonBranche

        personne = make_personne(session)
        _generer(client, personne.id)
        # Les requises arrivent SANS passer par un chemin qui annule
        # (simulation d'un chemin futur oublié) : insertion directe.
        for type_piece in (
            "piece_identite", "justificatif_domicile", "releve_bancaire", "rib",
        ):
            _poser_piece(session, personne.id, type_piece)
        # La relance est échue : le cron passe.
        session.execute(
            sa.update(EmailProgramme)
            .where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "relance_pieces",
            )
            .values(envoyer_le=datetime.now(timezone.utc) - timedelta(hours=1))
        )
        # Les courriels échus que la base de développement porte déjà (alerte
        # de conformité du cabinet, par exemple) sortent de la fenêtre, dans
        # la transaction du test : le bilan ne compte que cette personne.
        session.execute(
            sa.update(EmailProgramme)
            .where(
                EmailProgramme.statut == "en_attente",
                sa.or_(
                    EmailProgramme.personne_id.is_(None),
                    EmailProgramme.personne_id != personne.id,
                ),
            )
            .values(envoyer_le=datetime.now(timezone.utc) + timedelta(days=1))
        )
        session.flush()
        bilan = envoyer_emails_dus(session, NonBranche())
        assert bilan["annules"] == 1
        assert bilan["laisses"] == 0
        assert _relances(session, personne.id, statut="annule") != []
        assert _relances(session, personne.id, statut="en_attente") == []

    def test_une_relance_echue_sur_dossier_incomplet_suit_le_chemin_normal(
        self, client: TestClient, session: SessionSql
    ) -> None:
        from datetime import datetime, timedelta, timezone

        from app.envoyer_emails import envoyer_emails_dus
        from app.services.emails import NonBranche

        personne = make_personne(session)
        _generer(client, personne.id)
        session.execute(
            sa.update(EmailProgramme)
            .where(
                EmailProgramme.personne_id == personne.id,
                EmailProgramme.type == "relance_pieces",
            )
            .values(envoyer_le=datetime.now(timezone.utc) - timedelta(hours=1))
        )
        session.flush()
        bilan = envoyer_emails_dus(session, NonBranche())
        # NonBranche n'envoie rien : les relances restent en attente,
        # jamais annulées (le dossier est incomplet).
        assert bilan["annules"] == 0
        assert len(_relances(session, personne.id, statut="en_attente")) == 1


def test_la_relance_signe_avec_la_signature_libre_du_cgp(
    session: SessionSql,
) -> None:
    """Un CGP qui a écrit sa signature dans les Réglages la voit AUSSI sur ses
    relances de pièces. Avant, les relances gardaient la signature calculée :
    il signait deux fois différemment selon le mail."""
    from app.models.organisation import Utilisateur
    from tests.socle import ID_UTILISATEUR_DEV

    cgp = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    cgp.signature_mail = "Julien CHARPIN\nConseiller associé\n06 11 22 33 44"
    session.flush()

    personne, _ = make_prospect_avec_opportunite(session, nom="Clement")
    personne.email = "s.clement@exemple.fr"
    session.flush()

    from app.services.relances_pieces import rendre_relance

    _, corps = rendre_relance(
        session, personne, "https://crm.test/depot/jeton", ID_UTILISATEUR_DEV
    )
    assert "Conseiller associé" in corps
    assert "Conseiller en gestion de patrimoine" not in corps
