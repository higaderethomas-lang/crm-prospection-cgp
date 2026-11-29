"""Endpoints CGP du lien de dépôt : obtenir ou
créer (le lien vivant se réutilise), renouveler
explicitement, état du bloc de la fiche (chemin relisible), révoquer.
Périmètre cabinet comme partout."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.depot import LienDepot
from app.models.reglementaire import PieceDossier
from app.routers import depot
from app.routers.depot import GardeParIp
from app.services import lien_depot
from tests.factories import make_cabinet, make_personne

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    """Les tests qui rebondissent sur la route publique ne doivent pas
    hériter du compteur IP des tests précédents."""
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


def _generer(client: TestClient, personne_id) -> dict:
    reponse = client.post(f"/api/v1/personnes/{personne_id}/lien-depot")
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


class TestGenerer:
    def test_rend_le_clair_le_chemin_et_son_echeance(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        corps = _generer(client, personne.id)
        assert corps["chemin"] == f"/depot/{corps['jeton']}"
        # Échéance glissante de 30 jours.
        assert corps["expire_le"] is not None
        # Le lien s'ouvre côté public avec le clair rendu.
        assert client.get(f"/api/v1/depot/{corps['jeton']}").status_code == 200
        # Le clair n'est stocké nulle part : la base ne porte que l'empreinte.
        lien = session.execute(
            sa.select(LienDepot).where(LienDepot.personne_id == personne.id)
        ).scalars().one()
        assert corps["jeton"] not in lien.jeton_empreinte

    def test_obtenir_rend_le_lien_vivant_sans_le_revoquer(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Obtenir ou créer : un second POST rend le
        MÊME lien, rien n'est révoqué en silence."""
        personne = make_personne(session)
        premier = _generer(client, personne.id)
        second = _generer(client, personne.id)
        assert second["jeton"] == premier["jeton"]
        assert client.get(f"/api/v1/depot/{premier['jeton']}").status_code == 200
        assert len(session.execute(
            sa.select(LienDepot).where(LienDepot.personne_id == personne.id)
        ).scalars().all()) == 1

    def test_renouveler_explicite_revoque_le_precedent(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """La révocation n'arrive QUE sur renouveler=true (bouton
        Renouveler de la fiche) : l'ancien meurt au message unique, le
        successeur fait foi."""
        personne = make_personne(session)
        premier = _generer(client, personne.id)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/lien-depot",
            params={"renouveler": "true"},
        )
        assert reponse.status_code == 201, reponse.text
        second = reponse.json()
        assert second["jeton"] != premier["jeton"]
        assert client.get(f"/api/v1/depot/{premier['jeton']}").status_code == 404
        assert client.get(f"/api/v1/depot/{second['jeton']}").status_code == 200

    def test_un_lien_vivant_non_relisible_est_remplace(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Lien ancien sans jeton chiffré (jeton_chiffre nul) : obtenir ne
        peut pas rendre son clair, il le remplace : seul cas où un POST
        sans renouveler révoque."""
        personne = make_personne(session)
        premier = _generer(client, personne.id)
        lien = session.execute(
            sa.select(LienDepot).where(LienDepot.personne_id == personne.id)
        ).scalars().one()
        lien.jeton_chiffre = None
        session.flush()
        second = _generer(client, personne.id)
        assert second["jeton"] != premier["jeton"]
        assert client.get(f"/api/v1/depot/{premier['jeton']}").status_code == 404
        assert client.get(f"/api/v1/depot/{second['jeton']}").status_code == 200

    def test_hors_perimetre_404_sans_ecriture(
        self, client: TestClient, session: SessionSql
    ) -> None:
        autre = make_cabinet(session)
        personne = make_personne(session, cabinet_id=autre.id)
        reponse = client.post(f"/api/v1/personnes/{personne.id}/lien-depot")
        assert reponse.status_code == 404
        assert session.execute(
            sa.select(LienDepot).where(LienDepot.personne_id == personne.id)
        ).scalars().all() == []

    def test_exige_une_session(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        for methode in ("post", "get", "delete"):
            reponse = getattr(client_anonyme, methode)(
                f"/api/v1/personnes/{personne.id}/lien-depot"
            )
            assert reponse.status_code == 401


class TestEtat:
    def test_jamais_cree(self, client: TestClient, session: SessionSql) -> None:
        personne = make_personne(session)
        reponse = client.get(f"/api/v1/personnes/{personne.id}/lien-depot")
        assert reponse.status_code == 200
        assert reponse.json() == {
            "etat": "aucun",
            "cree_le": None,
            "expire_le": None,
            "ouvert_le": None,
            "revocable": False,
            "chemin": None,
            "nb_pieces_recues": 0,
            "derniere_piece_le": None,
            # Ce que le client doit encore déposer : sans pipe
            # en cours, les deux pièces requises du référentiel.
            "pieces_manquantes": [
                {"type": "piece_identite", "libelle": "Pièce d'identité"},
                {"type": "justificatif_domicile", "libelle": "Justificatif de domicile"},
            ],
        }

    def test_vivant_puis_ouvert(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        corps = _generer(client, personne.id)
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["etat"] == "vivant"
        assert etat["revocable"] is True
        assert etat["expire_le"] == corps["expire_le"]
        # Le lien vivant se relit sur la fiche : le GET
        # rend le chemin en clair, affiché en permanence avec Copier.
        assert etat["chemin"] == corps["chemin"]
        assert etat["ouvert_le"] is None
        # Le client ouvre sa page : la fiche le voit.
        assert client.get(f"/api/v1/depot/{corps['jeton']}").status_code == 200
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["ouvert_le"] is not None

    def test_expire_mention_explicite(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Un lien mort de vieillesse se voit sur la fiche, il ne redevient
        pas « aucun »."""
        personne = make_personne(session)
        _generer(client, personne.id)
        lien = session.execute(
            sa.select(LienDepot).where(LienDepot.personne_id == personne.id)
        ).scalars().one()
        lien.expire_le = datetime.now(timezone.utc) - timedelta(days=1)
        session.flush()
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["etat"] == "expire"
        assert etat["revocable"] is False
        # Un lien mort ne se relit pas : le chemin ne sort que sur un vivant.
        assert etat["chemin"] is None
        assert etat["cree_le"] is not None

    def test_compte_les_pieces_client_du_dossier(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Toutes les pièces client non supprimées de la personne, pas
        seulement celles du lien courant ; celles du CGP ne comptent pas."""
        personne = make_personne(session)
        _generer(client, personne.id)
        arrivee = datetime.now(timezone.utc)
        for nom, par_client in (("cni.pdf", True), ("rib.pdf", False)):
            session.add(
                PieceDossier(
                    personne_id=personne.id,
                    type="autre",
                    nom_fichier=nom,
                    chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
                    taille_octets=10,
                    mime="application/pdf",
                    deposee_par_client=par_client,
                    televerse_le=arrivee,
                )
            )
        session.flush()
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["nb_pieces_recues"] == 1
        assert etat["derniere_piece_le"] is not None
        # ISO UTC suffixé Z, jamais « +00:00 » : le front compare cet
        # horodatage à la mémoire de visite locale (badge) ; relu de Postgres
        # sans ce suffixe, il sortait avec l'offset local.
        assert etat["derniere_piece_le"].endswith("Z")
        assert etat["cree_le"].endswith("Z")


class TestPiecesDemandees:
    """Le choix du CGP : le
    portail, les relances et le bloc de la fiche suivent tous
    `relances_pieces.attendues_manquantes_par_personne`, source unique."""

    def test_sans_choix_le_defaut_est_le_calcul_par_etape(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        reponse = client.get(f"/api/v1/personnes/{personne.id}/pieces-demandees")
        assert reponse.status_code == 200
        corps = reponse.json()
        assert corps["personnalise"] is False
        # Sans pipe en cours, les REQUISES (mêmes deux que TestEtat).
        assert corps["pieces"] == ["piece_identite", "justificatif_domicile"]
        assert len(corps["referentiel"]) == 29
        assert {"type": "kbis", "libelle": "Extrait Kbis / RCS", "requis": False} \
            in corps["referentiel"]
        assert {
            "type": "piece_identite", "libelle": "Pièce d'identité", "requis": True,
        } in corps["referentiel"]

    def test_choisir_fige_le_choix_et_remplace_le_calcul_par_etape(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        reponse = client.put(
            f"/api/v1/personnes/{personne.id}/pieces-demandees",
            json={"pieces": ["kbis", "statuts_sci", "piece_identite"]},
        )
        assert reponse.status_code == 200
        corps = reponse.json()
        assert corps["personnalise"] is True
        # Ordre du référentiel, pas celui de la requête.
        assert corps["pieces"] == ["piece_identite", "statuts_sci", "kbis"]

        relu = client.get(f"/api/v1/personnes/{personne.id}/pieces-demandees").json()
        assert relu == corps

        # LE BLOC DE LA FICHE SUIT (même définition, sans nouveau lien) :
        # les REQUISES par défaut (justificatif de domicile) ont disparu, remplacées par le choix du CGP.
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert {p["type"] for p in etat["pieces_manquantes"]} == {
            "piece_identite", "statuts_sci", "kbis",
        }

    def test_une_liste_vide_reste_un_choix_pose(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Tout décocher n'est pas la même chose qu'un dossier jamais
        ouvert sur cet écran : le CGP a délibérément décidé de ne rien
        redemander à ce client-là."""
        personne = make_personne(session)
        client.put(
            f"/api/v1/personnes/{personne.id}/pieces-demandees", json={"pieces": []},
        )
        corps = client.get(
            f"/api/v1/personnes/{personne.id}/pieces-demandees"
        ).json()
        assert corps == {
            "personnalise": True, "pieces": [], "referentiel": corps["referentiel"],
        }
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["pieces_manquantes"] == []

    def test_un_id_inconnu_est_refuse(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        reponse = client.put(
            f"/api/v1/personnes/{personne.id}/pieces-demandees",
            json={"pieces": ["kbis", "ticket_de_caisse"]},
        )
        assert reponse.status_code == 422
        assert reponse.json()["erreur"]["code"] == "piece_inconnue"
        # Rien n'est écrit : ni la pièce connue, ni l'inconnue.
        assert client.get(
            f"/api/v1/personnes/{personne.id}/pieces-demandees"
        ).json()["personnalise"] is False

    def test_le_choix_du_cgp_arrive_aussi_sur_le_portail_public(
        self, client: TestClient, session: SessionSql
    ) -> None:
        """Le lien du client, déjà envoyé, s'actualise sans qu'on le
        renvoie : même source que le bloc de la fiche, `relances_pieces.attendues_manquantes`."""
        personne = make_personne(session)
        corps = _generer(client, personne.id)
        client.put(
            f"/api/v1/personnes/{personne.id}/pieces-demandees",
            json={"pieces": ["kbis"]},
        )
        page = client.get(f"/api/v1/depot/{corps['jeton']}").json()
        assert [p["type"] for p in page["pieces_attendues"]] == ["kbis"]


class TestRevoquer:
    def test_coupe_l_acces_et_la_fiche_repasse_a_aucun(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        corps = _generer(client, personne.id)
        reponse = client.delete(f"/api/v1/personnes/{personne.id}/lien-depot")
        assert reponse.status_code == 204
        assert client.get(f"/api/v1/depot/{corps['jeton']}").status_code == 404
        etat = client.get(f"/api/v1/personnes/{personne.id}/lien-depot").json()
        assert etat["etat"] == "aucun"

    def test_idempotent(self, client: TestClient, session: SessionSql) -> None:
        personne = make_personne(session)
        assert (
            client.delete(
                f"/api/v1/personnes/{personne.id}/lien-depot"
            ).status_code
            == 204
        )


class TestMailDuLienDeDepot:
    """Un bouton « Envoyer par mail » sur le lien de dépôt, avec un mail
    qui range par rubrique les pièces encore attendues, pour poursuivre les opérations."""

    def test_le_mail_porte_le_lien_et_les_pieces_attendues_par_rubrique(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        personne.email = "julien.petit@exemple.test"
        session.flush()
        lien = _generer(client, personne.id)
        client.put(
            f"/api/v1/personnes/{personne.id}/pieces-demandees",
            json={"pieces": ["piece_identite", "avis_imposition", "bulletin_salaire", "kbis"]},
        )
        reponse = client.get(f"/api/v1/personnes/{personne.id}/lien-depot/mail")
        assert reponse.status_code == 200, reponse.text
        mail = reponse.json()
        assert mail["destinataires"] == ["julien.petit@exemple.test"]
        assert mail["personne_id"] == str(personne.id)
        url = lien_depot.url_publique(lien["jeton"])
        assert mail["url"] == url and url in mail["corps"]
        corps = mail["corps"]
        assert corps.startswith("Bonjour Julien,")
        # Les rubriques dans l'ordre du dossier, chacune avec ses pièces.
        rubriques = ["Identité et famille", "Fiscalité", "Revenus", "Société"]
        positions = [corps.index(r) for r in rubriques]
        assert positions == sorted(positions)
        assert "- Votre pièce d'identité" in corps
        assert corps.index("Fiscalité") < corps.index("avis d'imposition") < corps.index("Revenus")
        assert "Banque" not in corps  # rubrique sans pièce attendue : absente
        assert "Bien cordialement," in corps

    def test_une_piece_deja_deposee_n_est_plus_demandee(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        _generer(client, personne.id)
        client.put(
            f"/api/v1/personnes/{personne.id}/pieces-demandees",
            json={"pieces": ["piece_identite", "avis_imposition"]},
        )
        session.add(PieceDossier(
            personne_id=personne.id, type="autre", type_piece="piece_identite", nom_fichier="cni.pdf",
            chemin_stockage=f"pieces/{uuid.uuid4()}.pdf", taille_octets=10, mime="application/pdf",
            deposee_par_client=True,
        ))
        session.flush()
        corps = client.get(f"/api/v1/personnes/{personne.id}/lien-depot/mail").json()["corps"]
        assert "pièce d'identité" not in corps.lower() and "avis d'imposition" in corps

    def test_sans_lien_vivant_rien_a_envoyer(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        reponse = client.get(f"/api/v1/personnes/{personne.id}/lien-depot/mail")
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "lien_depot_absent"

    def test_hors_perimetre_404(self, client: TestClient, session: SessionSql) -> None:
        autre = make_cabinet(session)
        personne = make_personne(session, cabinet_id=autre.id, conseiller_id=None)
        assert client.get(f"/api/v1/personnes/{personne.id}/lien-depot/mail").status_code == 404
