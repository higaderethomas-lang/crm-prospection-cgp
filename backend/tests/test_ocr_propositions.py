"""V2 du portail : le client Mistral (retry, refus),
l'analyse d'une pièce et la gate de validation champ par champ."""

import json
import uuid
from datetime import date

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.depot import PropositionExtraction
from app.models.crm import FichePatrimoniale
from app.models.reglementaire import PieceDossier
from app.services import mistral_ocr
from tests.factories import make_cabinet, make_personne
from tests.pieces_echantillons import _pdf_cni
from tests.test_lecture_avis_imposition import AVIS_COMPLET, _pdf_lignes
from tests.pieces_echantillons import _pdf_sans_texte


def _piece(session: SessionSql, personne_id, type_piece="piece_identite"):
    piece = PieceDossier(
        personne_id=personne_id,
        type="autre",
        type_piece=type_piece,
        nom_fichier="cni.pdf",
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10,
        mime="application/pdf",
    )
    session.add(piece)
    session.flush()
    return piece


@pytest.fixture
def mistral_configure(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")


@pytest.fixture
def stockage_lisible(monkeypatch):
    """PDF structurellement VALIDE (fix round 2/3, `lecture_pdf_bornee`
    exige que pdfplumber l'ouvre) : `_pdf_cni()` (DEUX pages, garde-fou
    contre `cni_face_manquante`), même quand `type_piece` n'est pas une
    pièce d'identité - son contenu réel ne compte pas ici, ces tests
    monkeypatchent `mistral_ocr.analyser_piece` ou lisent une ligne de
    tableau, jamais la MRZ elle-même."""
    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.lire_piece",
        lambda chemin: _pdf_cni(),
    )


class TestRespecterDebit:
    def test_l_attente_ne_tient_pas_le_verrou(self, monkeypatch):
        """Le verrou ne protège que l'horodatage, jamais la sieste :
        pendant qu'un thread attend son tour, le verrou
        doit rester libre pour les autres."""
        import threading
        import time as time_module

        monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.3)
        monkeypatch.setattr(mistral_ocr, "_dernier_appel_monotone", 0.0)
        mistral_ocr._respecter_debit()  # pose l'horodatage : le suivant attendra
        dormeur = threading.Thread(target=mistral_ocr._respecter_debit)
        dormeur.start()
        try:
            time_module.sleep(0.05)  # le dormeur est dans sa sieste
            libre = mistral_ocr._verrou_debit.acquire(timeout=0.1)
            if libre:
                mistral_ocr._verrou_debit.release()
            assert libre, "le verrou est tenu pendant l'attente"
        finally:
            dormeur.join(timeout=2)


class TestClientMistral:
    def test_retry_sur_429_puis_succes(self, monkeypatch, mistral_configure):
        """Statut transitoire : la même requête se rejoue (Retry-After
        respecté), sans dormir pour de vrai dans les tests."""
        monkeypatch.setattr("app.services.mistral_ocr.time.sleep", lambda s: None)
        monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)
        appels = []

        def repondre(requete: httpx.Request) -> httpx.Response:
            appels.append(requete.url.path)
            if len(appels) == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(
                200, json={"pages": [{"markdown": "Nom : PETIT"}]}
            )

        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(repondre)
        )
        assert client.ocr(b"%PDF-", "application/pdf") == "Nom : PETIT"
        assert appels == ["/v1/ocr", "/v1/ocr"]

    def test_4xx_client_ne_se_rejoue_pas(self, monkeypatch, mistral_configure):
        monkeypatch.setattr("app.services.mistral_ocr.time.sleep", lambda s: None)
        monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)
        appels = []

        def repondre(requete: httpx.Request) -> httpx.Response:
            appels.append(1)
            return httpx.Response(401)

        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(repondre)
        )
        with pytest.raises(mistral_ocr.ErreurMistral):
            client.ocr(b"%PDF-", "application/pdf")
        assert len(appels) == 1

    def test_extraction_json_object_schema_dans_le_prompt(
        self, monkeypatch, mistral_configure
    ):
        """`json_object` + schéma dans le prompt, jamais le mode json_schema
        strict qui corrompt parfois les clés."""
        monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)

        def repondre(requete: httpx.Request) -> httpx.Response:
            corps = json.loads(requete.content)
            assert corps["response_format"] == {"type": "json_object"}
            assert "date_naissance" in corps["messages"][0]["content"]
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"nom": "PETIT", "prenom": "Zoé",
                                     "date_naissance": "1980-01-02",
                                     "date_expiration": None}
                                )
                            }
                        }
                    ]
                },
            )

        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(repondre)
        )
        champs = client.extraire("texte", mistral_ocr.ChampsPieceIdentite)
        assert champs["nom"] == "PETIT"
        assert champs["date_expiration"] is None


class TestAnalyser:
    def test_tout_type_analysable_a_une_regle_locale(self) -> None:
        """Aucun type analysable n'a plus besoin du réseau pour tenter sa
        lecture.

        Ce test a remplacé `test_sans_cle_409`, et pour la deuxième fois
        pour le même motif : la porte `mistral_non_configure` s'est vidée
        de ses derniers occupants. La pièce d'identité en est sortie
        (sa bande se lit en local), puis le justificatif de domicile (son
        lecteur existait déjà sans que cette voie l'appelle).

        C'est l'invariant qui compte maintenant : un type qu'on déclare
        analysable DOIT avoir une règle locale, sinon le dépôt d'un client
        sans clé Mistral ne rend rien du tout. Le jour où un type entre
        dans `SCHEMAS_PAR_TYPE` sans lecteur, ce test rougit avant la
        production.
        """
        analysables = set(mistral_ocr.SCHEMAS_PAR_TYPE) | set(
            mistral_ocr.TYPES_VERS_UNE_LIGNE
        )
        lus_localement = set(mistral_ocr.TYPES_LUS_PAR_LA_REGLE) | set(
            mistral_ocr.TYPES_VERS_UNE_LIGNE
        )
        assert analysables <= lus_localement

    def test_sans_regle_ni_cle_409(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """La porte tient toujours, pour le jour où un type n'aura pas de
        règle : le type est retiré de la liste des lus localement, et le
        refus doit tomber AVANT toute lecture du fichier."""
        # La clé se neutralise EXPLICITEMENT : depuis qu'une vraie
        # MISTRAL_API_KEY vit dans la .env des postes, compter
        # sur son absence rendait ce test dépendant de l'environnement
        # (et le endpoint partait en vrai appel réseau).
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        monkeypatch.setattr(mistral_ocr, "TYPES_LUS_PAR_LA_REGLE", frozenset())
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="justificatif_domicile")
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "mistral_non_configure"

    def test_type_non_analysable_409(
        self, client: TestClient, session: SessionSql, mistral_configure
    ) -> None:
        personne = make_personne(session)
        # Un type du référentiel qu'AUCUN lecteur ne couvre encore (le
        # Kbis, l'ancien exemple, est désormais analysable).
        piece = _piece(session, personne.id, type_piece="origine_fonds")
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "type_non_analysable"
        # Le LIBELLÉ, jamais l'id technique (le toast crachait
        # « releve_scpi, taxe_fonciere... » au conseiller).
        assert "origine_fonds" not in reponse.json()["erreur"]["message"]
        assert "origine des fonds" in reponse.json()["erreur"]["message"]

    def test_une_piece_sans_type_dit_le_geste(
        self, client: TestClient, session: SessionSql, mistral_configure
    ) -> None:
        """Le refus d'une pièce SANS type nomme le geste : la typer. C'est
        le cas de pièces déposées sans type en prod, et le sélecteur est à
        côté du bouton."""
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece=None)
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 409
        assert "choisissez-le" in reponse.json()["erreur"]["message"]

    def test_l_analyse_propose_sans_rien_ecrire(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        """La gate : les champs extraits deviennent des propositions, la
        personne ne bouge pas d'un octet."""
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: {
                "nom": "PETIT", "date_naissance": "1980-01-02",
                "date_expiration": "2031-05-06",
            },
        )
        personne = make_personne(session, nom="Durand")
        piece = _piece(session, personne.id)
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 200, reponse.text
        elements = reponse.json()["elements"]
        assert {(e["champ"], e["champ_cible"]) for e in elements} == {
            ("nom", True), ("date_naissance", True), ("date_expiration", False),
        }
        assert all(e["statut"] == "proposee" for e in elements)
        session.expire_all()
        assert personne.nom == "DURAND"
        assert personne.date_naissance is None

    def test_une_valeur_deja_sur_la_fiche_ne_se_propose_pas(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: {"nom": "Durand", "prenom": "Zoé"},
        )
        personne = make_personne(session, nom="Durand", prenom="Zoé")
        piece = _piece(session, personne.id)
        assert (
            client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
            == []
        )

    def test_la_reanalyse_remplace_les_non_traitees(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        valeurs = {"nom": "PETIT"}
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: dict(valeurs),
        )
        personne = make_personne(session, nom="Durand")
        piece = _piece(session, personne.id)
        premiere = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()
        # La première proposition est acceptée : elle est l'histoire.
        assert (
            client.post(
                f"/api/v1/propositions-extraction/{premiere['elements'][0]['id']}/accepter"
            ).status_code
            == 200
        )
        valeurs.update({"nom": "PETIT-DURAND", "prenom": "Zoé"})
        client.post(f"/api/v1/pieces/{piece.id}/analyser")
        session.expire_all()
        statuts = sorted(
            session.execute(
                sa.select(
                    PropositionExtraction.champ, PropositionExtraction.statut
                ).where(PropositionExtraction.piece_id == piece.id)
            ).all()
        )
        # L'acceptée reste ; les nouvelles proposent nom et prénom (le nom
        # accepté vaut maintenant PETIT : PETIT-DURAND se re-propose).
        assert ("nom", "acceptee") in statuts
        assert ("nom", "proposee") in statuts
        assert ("prenom", "proposee") in statuts

    def test_une_extraction_plus_pauvre_n_efface_pas_le_deja_propose(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        """Une passe ne remplace QUE les champs qu'elle
        repropose. La lecture déterministe du dépôt (MRZ) lit une
        date d'expiration qu'un OCR de photo floue ne retrouve pas : il ne
        doit pas l'effacer au passage."""
        valeurs = {"nom": "PETIT", "date_expiration": "2031-05-06"}
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: dict(valeurs),
        )
        personne = make_personne(session, nom="Durand")
        piece = _piece(session, personne.id)
        client.post(f"/api/v1/pieces/{piece.id}/analyser")

        # Passe suivante : le nom seul, la date n'est pas relue.
        valeurs.clear()
        valeurs["nom"] = "PETIT-DURAND"
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()[
            "elements"
        ]

        # La réponse rend l'état de la pièce : le nom neuf ET la date
        # gardée.
        assert {(e["champ"], e["valeur"]) for e in elements} == {
            ("nom", "PETIT-DURAND"),
            ("date_expiration", "2031-05-06"),
        }
        session.expire_all()
        propositions = sorted(
            session.execute(
                sa.select(
                    PropositionExtraction.champ, PropositionExtraction.valeur
                ).where(
                    PropositionExtraction.piece_id == piece.id,
                    PropositionExtraction.statut == "proposee",
                )
            ).all()
        )
        assert propositions == [
            ("date_expiration", "2031-05-06"),
            ("nom", "PETIT-DURAND"),
        ]

    def test_panne_mistral_503(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        def lever(*args):
            raise mistral_ocr.ErreurMistral("panne")

        monkeypatch.setattr("app.routers.depot.mistral_ocr.analyser_piece", lever)
        personne = make_personne(session)
        piece = _piece(session, personne.id)
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 503
        assert reponse.json()["erreur"]["code"] == "ocr_indisponible"
        # Bornée à CETTE personne : sans le filtre, le compte
        # portait sur toute la table et virait au rouge sur une base de
        # développement qui porte déjà des propositions.
        assert (
            session.execute(
                sa.select(PropositionExtraction).where(
                    PropositionExtraction.personne_id == personne.id
                )
            )
            .scalars()
            .all()
            == []
        )


class TestGate:
    def _proposer(
        self, client, session, monkeypatch, champs, personne=None
    ):
        monkeypatch.setattr(
            "app.routers.depot.mistral_ocr.analyser_piece",
            lambda contenu, mime, type_piece: dict(champs),
        )
        personne = personne or make_personne(session, nom="Durand")
        piece = _piece(session, personne.id)
        corps = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()
        return personne, corps["elements"]

    def test_accepter_ecrit_le_champ_cible(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        personne, elements = self._proposer(
            client, session, monkeypatch, {"date_naissance": "1980-01-02"}
        )
        reponse = client.post(
            f"/api/v1/propositions-extraction/{elements[0]['id']}/accepter"
        )
        assert reponse.status_code == 200
        assert reponse.json()["statut"] == "acceptee"
        session.expire_all()
        assert personne.date_naissance == date(1980, 1, 2)

    def test_accepter_une_information_n_ecrit_rien(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        personne, elements = self._proposer(
            client, session, monkeypatch, {"date_expiration": "2031-05-06"}
        )
        assert (
            client.post(
                f"/api/v1/propositions-extraction/{elements[0]['id']}/accepter"
            ).status_code
            == 200
        )
        session.expire_all()
        assert personne.nom == "DURAND"

    def test_refuser_ne_touche_a_rien(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        personne, elements = self._proposer(
            client, session, monkeypatch, {"nom": "PETIT"}
        )
        reponse = client.post(
            f"/api/v1/propositions-extraction/{elements[0]['id']}/refuser"
        )
        assert reponse.status_code == 200
        assert reponse.json()["statut"] == "refusee"
        session.expire_all()
        assert personne.nom == "DURAND"

    def test_une_decision_ne_se_reprend_pas(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        _, elements = self._proposer(
            client, session, monkeypatch, {"nom": "PETIT"}
        )
        identifiant = elements[0]["id"]
        client.post(f"/api/v1/propositions-extraction/{identifiant}/refuser")
        reponse = client.post(
            f"/api/v1/propositions-extraction/{identifiant}/accepter"
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "deja_traitee"

    def test_date_illisible_409_sans_ecriture(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        personne, elements = self._proposer(
            client, session, monkeypatch, {"date_naissance": "02/01/1980"}
        )
        reponse = client.post(
            f"/api/v1/propositions-extraction/{elements[0]['id']}/accepter"
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "valeur_invalide"
        session.expire_all()
        assert personne.date_naissance is None

    @pytest.mark.parametrize(
        ("champ", "lue"),
        [
            ("nom", "PE\nTIT"),
            ("nom", "P" * 300),
            ("prenom", "Jean\rMarc"),
            ("code_postal", "ABCDE"),
            ("ville", "<b>Lyon</b>"),
        ],
    )
    def test_une_lecture_inexploitable_409_sans_ecriture(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch, champ, lue,
    ) -> None:
        """La lecture OCR se posait en `setattr` brut, sans les
        règles qu'une saisie à la main subit (borne, ligne unique, octet nul,
        forme de la coordonnée). Même issue que la date illisible.

        Depuis le contrôle de vraisemblance, une telle
        lecture n'est plus proposée du tout ; la garde d'acceptation reste
        pour les propositions posées avant, prouvée sur une ligne posée à
        la main."""
        personne, elements = self._proposer(
            client, session, monkeypatch, {champ: lue}
        )
        assert [e for e in elements if e["champ"] == champ] == []
        avant = getattr(personne, champ)
        proposition = PropositionExtraction(
            piece_id=_piece(session, personne.id).id,
            personne_id=personne.id,
            champ=champ,
            champ_cible=True,
            valeur=lue,
        )
        session.add(proposition)
        session.flush()
        reponse = client.post(
            f"/api/v1/propositions-extraction/{proposition.id}/accepter"
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "valeur_invalide"
        session.expire_all()
        assert getattr(personne, champ) == avant

    def test_un_nom_lu_est_rogne_comme_une_saisie(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        personne, elements = self._proposer(
            client, session, monkeypatch, {"nom": "  PETIT "}
        )
        reponse = client.post(
            f"/api/v1/propositions-extraction/{elements[0]['id']}/accepter"
        )
        assert reponse.status_code == 200
        session.expire_all()
        assert personne.nom == "PETIT"

    def test_hors_perimetre_404(
        self, client: TestClient, session: SessionSql, mistral_configure
    ) -> None:
        autre = make_cabinet(session)
        personne = make_personne(session, cabinet_id=autre.id)
        piece = _piece(session, personne.id)
        assert (
            client.post(f"/api/v1/pieces/{piece.id}/analyser").status_code == 404
        )
        assert (
            client.get(
                f"/api/v1/personnes/{personne.id}/propositions-extraction"
            ).status_code
            == 404
        )

    def test_liste_par_personne(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        personne, elements = self._proposer(
            client, session, monkeypatch, {"nom": "PETIT", "prenom": "Zoé"}
        )
        corps = client.get(
            f"/api/v1/personnes/{personne.id}/propositions-extraction"
        ).json()
        assert len(corps["elements"]) == 2
        assert corps["elements"][0]["nom_fichier"] == "cni.pdf"


class TestReponsesMistralMalformees:
    """Une réponse 200 hors contrat est une panne contenue
    (ErreurMistral -> 503), jamais un 500 ; le schéma recopié se déballe."""

    def _client(self, monkeypatch, contenu_message):
        monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)
        return mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(
                lambda requete: httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": contenu_message}}]},
                )
            )
        )

    def test_contenu_non_json_contenu(self, monkeypatch, mistral_configure):
        client = self._client(monkeypatch, "je ne suis pas du JSON")
        with pytest.raises(mistral_ocr.ErreurMistral):
            client.extraire("texte", mistral_ocr.ChampsPieceIdentite)

    def test_schema_recopie_deballe(self, monkeypatch, mistral_configure):
        """Cas observé : le modèle recopie le schéma autour des
        valeurs. Sans déballage, toutes les propositions seraient
        silencieusement vides."""
        client = self._client(
            monkeypatch,
            json.dumps(
                {
                    "properties": {"nom": "PETIT", "prenom": "Zoé"},
                    "title": "ChampsPieceIdentite",
                    "type": "object",
                }
            ),
        )
        champs = client.extraire("texte", mistral_ocr.ChampsPieceIdentite)
        assert champs["nom"] == "PETIT"

    def test_200_non_json_contenu(self, monkeypatch, mistral_configure):
        monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)
        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(
                lambda requete: httpx.Response(200, text="<html>proxy</html>")
            )
        )
        with pytest.raises(mistral_ocr.ErreurMistral):
            client.ocr(b"%PDF-", "application/pdf")


class TestAvisImposition:
    """La cascade de l'avis : la règle d'abord, l'IA
    seulement si elle ne conclut pas. Et l'acceptation qui écrit le BILAN,
    pas les colonnes de `personne`."""

    @pytest.fixture
    def ia_interdite(self, monkeypatch):
        """Rend tout appel au fournisseur bruyant : le test échoue si le
        chemin déterministe a laissé partir un octet."""

        class ClientRefuse:
            def __init__(self, *args, **kwargs):
                raise AssertionError("l'IA a été appelée alors que la règle a conclu")

        monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientRefuse)

    def _deposer_avis(self, session, monkeypatch, lignes, personne=None):
        personne = personne or make_personne(session, nom="Roussel")
        piece = _piece(session, personne.id, type_piece="avis_imposition")
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_lignes(lignes),
        )
        return personne, piece

    def test_le_deterministe_conclut_sans_appeler_l_ia(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch, ia_interdite,
    ) -> None:
        """LE point clé : un avis natif se lit en local, gratuitement,
        et aucun octet ne sort du serveur."""
        personne, piece = self._deposer_avis(session, monkeypatch, AVIS_COMPLET)
        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse.status_code == 200, reponse.text
        champs = {e["champ"]: e["valeur"] for e in reponse.json()["elements"]}
        assert champs["revenuFiscalReference"] == "116480"
        assert champs["plafond_epargne_retraite"] == "6240"

    def test_les_cibles_du_bilan_et_le_reste_en_information(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch, ia_interdite,
    ) -> None:
        personne, piece = self._deposer_avis(session, monkeypatch, AVIS_COMPLET)
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        cibles = {e["champ"] for e in elements if e["champ_cible"]}
        informations = {e["champ"] for e in elements if not e["champ_cible"]}
        assert "personne1.revenuAnnuel" in cibles
        assert "impotRevenu" in cibles
        assert "tmi" in cibles
        assert "ifi" in cibles and "ifiMontant" in cibles
        # L'adresse en UNE proposition, plus trois morceaux.
        assert "adresse" in cibles
        assert not {"codePostal", "ville"} & {e["champ"] for e in elements}
        # Le bilan n'a pas de champ pour ceux-là : ils s'affichent, ils ne
        # s'écrivent pas (on n'invente pas de champ dans FicheData).
        assert {"plafond_epargne_retraite", "revenus_fonciers_nets",
                "revenus_capitaux_mobiliers", "bic_bnc_ba"} <= informations
        # La gate : rien n'a bougé, ni sur la personne ni dans le bilan.
        session.expire_all()
        assert session.get(FichePatrimoniale, personne.id) is None

    def test_la_tmi_est_ramenee_au_palier_du_bareme(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch, ia_interdite,
    ) -> None:
        """Le Select du front n'accepte que les cinq paliers : une TMI hors
        palier s'arrondit au plus proche, elle ne se propose pas telle
        quelle."""
        personne, piece = self._deposer_avis(
            session, monkeypatch,
            ["Revenu fiscal de reference 42 000", "Taux marginal d'imposition 14 %"],
        )
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        assert {"tmi": "11%"}.items() <= {
            e["champ"]: e["valeur"] for e in elements
        }.items()

    def test_une_proposition_d_avant_sur_nbparts_vise_nbpartssaisi(
        self, client: TestClient, session: SessionSql,
    ) -> None:
        """`nbParts` est la valeur retenue que l'écran
        réécrit à chaque enregistrement. Une proposition d'avis posée avant,
        encore en attente, se lit et s'accepte sur `nbPartsSaisi`."""
        personne = make_personne(session, nom="Roussel")
        piece = _piece(session, personne.id, type_piece="avis_imposition")
        proposition = PropositionExtraction(
            piece_id=piece.id, personne_id=personne.id, champ="nbParts",
            champ_cible=True, valeur="2.5",
        )
        session.add(proposition)
        session.flush()
        elements = client.get(
            f"/api/v1/personnes/{personne.id}/propositions-extraction"
        ).json()["elements"]
        assert [e["champ"] for e in elements if e["id"] == str(proposition.id)] == ["nbPartsSaisi"]
        reponse = client.post(f"/api/v1/propositions-extraction/{proposition.id}/accepter")
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["champ"] == "nbPartsSaisi"
        session.expire_all()
        donnees = session.get(FichePatrimoniale, personne.id).donnees
        assert donnees["nbPartsSaisi"] == "2.5"
        assert "nbParts" not in donnees

    def test_relire_l_avis_remplace_la_proposition_d_avant_sur_nbparts(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch, ia_interdite,
    ) -> None:
        """Une proposition en attente sur `nbParts` est remplacée par la
        relecture (pas deux propositions concurrentes sur la même case), et
        une valeur refusée sous l'ancien nom ne revient pas sous le nouveau."""
        personne, piece = self._deposer_avis(session, monkeypatch, AVIS_COMPLET)
        session.add(PropositionExtraction(
            piece_id=piece.id, personne_id=personne.id, champ="nbParts",
            champ_cible=True, valeur="2",
        ))
        session.flush()
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        assert [e["valeur"] for e in elements if e["champ"] == "nbPartsSaisi"] == ["3"]
        restantes = session.execute(
            sa.select(PropositionExtraction.champ).where(
                PropositionExtraction.piece_id == piece.id,
                PropositionExtraction.statut == "proposee",
            )
        ).scalars().all()
        assert "nbParts" not in restantes

        personne2, piece2 = self._deposer_avis(session, monkeypatch, AVIS_COMPLET)
        session.add(PropositionExtraction(
            piece_id=piece2.id, personne_id=personne2.id, champ="nbParts",
            champ_cible=True, valeur="3", statut="refusee",
        ))
        session.flush()
        elements = client.post(f"/api/v1/pieces/{piece2.id}/analyser").json()["elements"]
        assert [e for e in elements if e["champ"] == "nbPartsSaisi"] == []

    def test_accepter_ecrit_dans_le_bilan_pas_sur_la_personne(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch, ia_interdite,
    ) -> None:
        personne, piece = self._deposer_avis(session, monkeypatch, AVIS_COMPLET)
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        par_champ = {e["champ"]: e["id"] for e in elements}
        for champ in ("tmi", "revenuFiscalReference", "ifi", "personne1.revenuAnnuel"):
            assert client.post(
                f"/api/v1/propositions-extraction/{par_champ[champ]}/accepter"
            ).status_code == 200
        session.expire_all()
        donnees = session.get(FichePatrimoniale, personne.id).donnees
        assert donnees["tmi"] == "30%"
        assert donnees["revenuFiscalReference"] == "116480"
        # Un booléen du bilan redevient un booléen JSON, pas la chaîne
        # « true » (typage partagé avec l'analyse des RDV).
        assert donnees["ifi"] is True
        assert donnees["personne1"]["revenuAnnuel"] == "62400"
        # `ville` d'un AVIS vise le bilan, jamais la colonne de `personne` :
        # c'est le type de la pièce qui tranche, pas le nom du champ.
        assert personne.ville is None

    def test_une_valeur_deja_au_bilan_ne_se_propose_pas(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch, ia_interdite,
    ) -> None:
        personne = make_personne(session, nom="Roussel")
        session.add(
            FichePatrimoniale(
                personne_id=personne.id, donnees={"revenuFiscalReference": "116480"}
            )
        )
        session.flush()
        _, piece = self._deposer_avis(session, monkeypatch, AVIS_COMPLET, personne)
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        assert "revenuFiscalReference" not in {e["champ"] for e in elements}
        assert "nbPartsSaisi" in {e["champ"] for e in elements}

    def test_sans_couche_texte_l_ia_prend_la_main_et_la_regle_relit_l_ocr(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch,
    ) -> None:
        """PDF scanné : la règle ne conclut pas sur la couche texte, l'OCR
        rend le markdown, la règle le relit d'abord et l'IA ne comble que
        ce qui manque (elle n'écrase jamais)."""
        appels = []

        class ClientFactice:
            def __init__(self, *args, **kwargs):
                pass

            def ocr(self, contenu, mime):
                appels.append("ocr")
                return (
                    "| Revenu fiscal de reference | 90 000 |\n"
                    "| Impot sur le revenu net | 12 000 |\n"
                    # Les deux montants que le modèle rend sont écrits
                    # dans le texte : sinon l'ancrage les refuse.
                    "| Revenu brut global | 111 111 |\n"
                    "| Report disponible | 5 000 |\n"
                )

            def extraire(self, texte, schema):
                appels.append("extraire")
                # Le modèle se trompe sur le RFR et apporte le plafond PER
                # que la règle n'a pas trouvé dans ce markdown-là.
                return {
                    "revenu_fiscal_reference": 111111,
                    "plafond_epargne_retraite": 5000,
                }

        monkeypatch.setattr(mistral_ocr, "ClientMistral", ClientFactice)
        personne, piece = self._deposer_avis(
            session, monkeypatch, ["Document scanne sans rubrique lisible"]
        )
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        champs = {e["champ"]: e["valeur"] for e in elements}
        assert appels == ["ocr", "extraire"]
        # La règle a lu 90 000 dans le markdown : l'IA ne l'écrase pas.
        assert champs["revenuFiscalReference"] == "90000"
        assert champs["impotRevenu"] == "12000"
        # Ce que la règle n'a pas trouvé, l'IA le complète.
        assert champs["plafond_epargne_retraite"] == "5000"


class TestKbisVersLaListeDeSocietes:
    """Le Kbis alimente le patrimoine professionnel, devenu une LISTE de
    sociétés : il propose UNE ligne, jamais deux champs
    plats que l'écran ne lit plus."""

    def _deposer_kbis(self, session, monkeypatch, personne=None):
        from tests.test_lecture_bulletin_taxe import KBIS

        personne = personne or make_personne(session, nom="Roussel")
        piece = _piece(session, personne.id, type_piece="kbis")
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_lignes(KBIS.splitlines()),
        )
        return personne, piece

    def test_une_seule_proposition_pour_toute_la_societe(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        personne, piece = self._deposer_kbis(session, monkeypatch)

        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]

        societes = [e for e in elements if e["champ"] == "societes"]
        assert len(societes) == 1
        assert societes[0]["champ_cible"] is True
        assert "Belvedere Gestion" in societes[0]["valeur"]
        # Les deux champs plats d'hier ne sont plus proposés : les accepter
        # écrirait dans des clés que la fiche ne lit plus.
        assert {"nomSociete", "formeSociete"}.isdisjoint(
            {e["champ"] for e in elements}
        )

    def test_accepter_ajoute_la_societe_a_la_liste(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        personne, piece = self._deposer_kbis(session, monkeypatch)
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        societe = next(e for e in elements if e["champ"] == "societes")

        assert client.post(
            f"/api/v1/propositions-extraction/{societe['id']}/accepter"
        ).status_code == 200

        session.expire_all()
        donnees = session.get(FichePatrimoniale, personne.id).donnees
        # `activite` : le lecteur de Kbis lisait déjà
        # l'activité et ne la proposait pas, alors que le front porte la
        # case (« activité : ce que l'entreprise fait, en clair »). Elle
        # n'est PAS dans `LIGNE_SOCIETE_VIDE` : une ligne ne la porte que
        # lorsqu'un document l'a rendue, comme le type le dit du bilan.
        assert donnees["societes"] == [
            {
                "nom": "Belvedere Gestion",
                "forme": "Societe par actions simplifiee",
                "valorisation": "",
                "parts": "",
                "attribution": "Commun",
                "activite": "Conseil en systemes informatiques",
            }
        ]

    def test_le_meme_kbis_reanalyse_ne_propose_pas_deux_fois(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """Le rapprochement se fait sur le NOM : deux Kbis de la même
        entreprise ne font pas deux lignes de patrimoine.

        La ligne en place porte TOUT ce que le Kbis rend :
        une ligne qui APPORTE une valeur neuve se propose
        pour COMPLÉTER - seule la pièce qui n'apprend rien se tait, et
        c'est elle que ce test dépose.
        """
        personne = make_personne(session, nom="Roussel")
        session.add(
            FichePatrimoniale(
                personne_id=personne.id,
                donnees={
                    "societes": [
                        {
                            "nom": "Belvedere Gestion",
                            "forme": "Societe par actions simplifiee",
                            "valorisation": "250000",
                            "parts": "",
                            "attribution": "personne1",
                            "activite": "Conseil en systemes informatiques",
                        }
                    ]
                },
            )
        )
        session.flush()
        _, piece = self._deposer_kbis(session, monkeypatch, personne)

        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]

        assert "societes" not in {e["champ"] for e in elements}

    def test_une_ligne_qui_apporte_du_neuf_se_propose_et_complete(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """La pièce déposée APRÈS une première
        (mêmes nom, valeurs en plus - la liasse après le Kbis) était jetée
        comme doublon sur le nom seul, et tout ce qu'elle apportait était
        perdu. Elle se propose, et son acceptation COMPLÈTE la ligne :
        jamais une deuxième entreprise, jamais une case saisie écrasée."""
        personne = make_personne(session, nom="Roussel")
        session.add(
            FichePatrimoniale(
                personne_id=personne.id,
                donnees={
                    "societes": [
                        {
                            "nom": "Belvedere Gestion",
                            "forme": "",
                            "valorisation": "250000",
                            "parts": "",
                            "attribution": "personne1",
                        }
                    ]
                },
            )
        )
        session.flush()
        _, piece = self._deposer_kbis(session, monkeypatch, personne)

        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        societe = next(e for e in elements if e["champ"] == "societes")
        assert client.post(
            f"/api/v1/propositions-extraction/{societe['id']}/accepter"
        ).status_code == 200

        session.expire_all()
        donnees = session.get(FichePatrimoniale, personne.id).donnees
        assert len(donnees["societes"]) == 1
        ligne = donnees["societes"][0]
        # Ce que le conseiller avait saisi ne bouge pas ; ce que la pièce
        # apporte remplit les cases vides.
        assert ligne["valorisation"] == "250000"
        assert ligne["attribution"] == "personne1"
        assert ligne["forme"] == "Societe par actions simplifiee"
        assert ligne["activite"] == "Conseil en systemes informatiques"


class TestAvisSansCleMistral:
    """Constat de prod : la clé Mistral n'est pas posée (le
    préalable RGPD n'est pas signé), et l'analyse était éteinte EN BLOC.
    Or l'avis d'imposition natif se lit par une règle locale qui n'a jamais
    eu besoin d'elle, et c'est le seul type qui alimente le bilan."""

    def test_l_avis_natif_s_analyse_sans_cle_et_sans_reseau(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        # Tout appel réseau ferait échouer le test : la règle doit conclure
        # seule, sur la couche texte du PDF.
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: pytest.fail("aucun appel réseau ne doit partir"),
        )
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_lignes(AVIS_COMPLET),
        )
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="avis_imposition")

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 200
        assert len(reponse.json()["elements"]) > 0

    def test_l_avis_illisible_s_arrete_sans_rien_envoyer(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """La règle ne conclut pas (avis scanné) : la cascade DOIT s'arrêter.
        Poursuivre enverrait la pièce du client à Mistral avec un jeton vide,
        pour se faire refuser en 401 : la donnée serait sortie, ce que le
        préalable RGPD interdit."""
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: pytest.fail("aucun octet ne doit sortir sans clé"),
        )
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_sans_texte(),
        )
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="avis_imposition")

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "ocr_non_configure"


class TestPieceIdentiteSansCleMistral:
    """Même correctif que l'avis, pour la même raison : une pièce
    d'identité déposée doit remplir la CNI et le numéro de la pièce.

    La bande de lecture automatique est locale et vérifiée par ses clés de
    contrôle. Exiger la clé Mistral pour l'atteindre éteignait, là encore,
    le seul chemin qui n'a jamais eu besoin d'elle.
    """

    def test_la_bande_se_lit_sans_cle_et_sans_reseau(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: pytest.fail("aucun appel réseau ne doit partir"),
        )
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_cni(),
        )
        personne = make_personne(session, nom="Mercier", prenom="Julien")
        piece = _piece(session, personne.id, type_piece="piece_identite")

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 200, reponse.text
        session.expire_all()
        donnees = session.get(FichePatrimoniale, personne.id).donnees
        assert donnees["personne1"]["numPiece"] == "D4A2B7C91"

    def test_une_bande_illisible_s_arrete_sans_rien_envoyer(
        self, client: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """La borne est la même que pour l'avis : ce que la règle ne lit
        pas ne part pas chez un fournisseur avec un jeton vide."""
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: pytest.fail("aucun octet ne doit sortir sans clé"),
        )
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_piece",
            lambda chemin: _pdf_sans_texte(),
        )
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="piece_identite")

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "ocr_non_configure"


class TestRetyperPiece:
    """Le portail rend le typage facultatif, une pièce déposée
    « Sans précision » arrive en `autre` et n'était analysable par rien."""

    def test_le_cgp_nomme_une_piece_deposee_sans_precision(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        piece = PieceDossier(
            personne_id=personne.id,
            type="autre",
            type_piece=None,
            nom_fichier="Avis d'imposition 2024.pdf",
            chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
            taille_octets=10,
            mime="application/pdf",
        )
        session.add(piece)
        session.flush()

        reponse = client.patch(
            f"/api/v1/pieces/{piece.id}/type",
            json={"type_piece": "avis_imposition"},
        )

        assert reponse.status_code == 204
        session.refresh(piece)
        assert piece.type_piece == "avis_imposition"
        # `type` suit le type fin quand l'enum CGP historique le connaît.
        assert piece.type == "avis_imposition"

    def test_un_type_hors_referentiel_est_refuse(
        self, client: TestClient, session: SessionSql
    ) -> None:
        personne = make_personne(session)
        piece = _piece(session, personne.id)

        reponse = client.patch(
            f"/api/v1/pieces/{piece.id}/type",
            json={"type_piece": "chose_inventee"},
        )

        assert reponse.status_code == 422
        assert reponse.json()["erreur"]["code"] == "type_piece_inconnu"

    def test_hors_perimetre_404(
        self, client: TestClient, session: SessionSql
    ) -> None:
        hors = make_cabinet(session)
        personne = make_personne(session, cabinet_id=hors.id)
        piece = _piece(session, personne.id)

        reponse = client.patch(
            f"/api/v1/pieces/{piece.id}/type",
            json={"type_piece": "avis_imposition"},
        )

        assert reponse.status_code == 404


class TestTypesOuverts:
    """Préalable RGPD levé : deux types de plus,
    choisis parce qu'ils remplissent le volet resté vide après le dépôt de
    prod, Revenus et charges."""

    def test_le_bulletin_vise_les_champs_du_bilan(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        """Les champs extraits sont traduits en dot-paths de FicheData :
        sans cette traduction ils retomberaient tous en information et
        n'écriraient jamais le bilan.

        Bulletin de DÉCEMBRE : c'est celui que le portail réclame, et le
        seul dont le cumul soit annuel."""
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: _FauxClient({
                "employeur": "ACME",
                "emploi": "Ingénieur",
                "periode": "2025-12",
                "net_imposable_cumul_annuel": "48000",
                "net_a_payer_du_mois": "3100",
            }),
        )
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="bulletin_salaire")

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 200, reponse.text
        vises = {(e["champ"], e["champ_cible"]) for e in reponse.json()["elements"]}
        assert ("personne1.employeur", True) in vises
        assert ("personne1.profession", True) in vises
        assert ("personne1.revenuAnnuel", True) in vises
        # Le net du MOIS reste une information : l'annualiser serait faux
        # (primes, treizième mois, mois partiels).
        assert ("net_a_payer_du_mois", False) in vises

    def test_la_taxe_fonciere_vise_la_charge_annuelle(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: _FauxClient({
                "montant_total": "1420",
                "commune": "Lyon",
            }),
        )
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="taxe_fonciere")

        reponse = client.post(f"/api/v1/pieces/{piece.id}/analyser")

        assert reponse.status_code == 200, reponse.text
        vises = {(e["champ"], e["champ_cible"]) for e in reponse.json()["elements"]}
        assert ("taxeFonciere", True) in vises
        assert ("commune", False) in vises

    def test_accepter_ecrit_le_bilan_et_pas_la_personne(
        self, client: TestClient, session: SessionSql,
        mistral_configure, stockage_lisible, monkeypatch,
    ) -> None:
        """Les deux nouveaux types sont dans TYPES_VERS_LE_BILAN : accepter
        écrit le JSONB du bilan, jamais une colonne de `personne`."""
        monkeypatch.setattr(
            "app.services.mistral_ocr.ClientMistral",
            lambda *a, **k: _FauxClient({"montant_total": "1420"}),
        )
        personne = make_personne(session)
        piece = _piece(session, personne.id, type_piece="taxe_fonciere")
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        cible = next(e for e in elements if e["champ"] == "taxeFonciere")

        reponse = client.post(
            f"/api/v1/propositions-extraction/{cible['id']}/accepter"
        )

        assert reponse.status_code == 200, reponse.text
        fiche = session.get(FichePatrimoniale, personne.id)
        assert fiche.donnees["taxeFonciere"] == "1420"


class _FauxClient:
    """Client Mistral de test : rend les champs demandés sans réseau. Le
    texte OCR porte leurs valeurs : un montant que le texte ne porte pas est
    refusé par l'ancrage (`lecture_pieces.ancrage`)."""

    def __init__(self, champs: dict) -> None:
        self._champs = champs

    def ocr(self, contenu, mime):
        return "texte ocr\n" + "\n".join(f"{v}" for v in self._champs.values())

    def extraire(self, texte, schema):
        return self._champs


class TestLignesDeTableau:
    """Un relevé de placement propose une LIGNE de
    `placementsFinanciers`. L'acceptation AJOUTE, elle ne remplace pas."""

    def _releve(self, session, personne_id, monkeypatch, contenu=b"%PDF-1.4"):
        from tests.test_lecture_bulletin_taxe import RELEVE_AV

        monkeypatch.setattr(
            "app.services.mistral_ocr.extraire_texte_pdf",
            lambda octets: RELEVE_AV,
        )
        return _piece(session, personne_id, type_piece="releve_assurance_vie")

    def test_accepter_ajoute_une_ligne_au_patrimoine(
        self, client: TestClient, session: SessionSql,
        stockage_lisible, monkeypatch,
    ) -> None:
        # Aucune clé : la lecture d'un relevé est déterministe seule.
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        personne = make_personne(session)
        piece = self._releve(session, personne.id, monkeypatch)

        reponse_analyse = client.post(f"/api/v1/pieces/{piece.id}/analyser")
        assert reponse_analyse.status_code == 200, reponse_analyse.text
        elements = reponse_analyse.json()["elements"]

        assert len(elements) == 1
        proposition = elements[0]
        assert proposition["champ"] == "placementsFinanciers"
        # Le conseiller lit une phrase, jamais un JSON.
        assert "Assurance-vie" in proposition["valeur"]
        assert "{" not in proposition["valeur"]

        reponse = client.post(
            f"/api/v1/propositions-extraction/{proposition['id']}/accepter"
        )

        assert reponse.status_code == 200, reponse.text
        fiche = session.get(FichePatrimoniale, personne.id)
        placements = fiche.donnees["placementsFinanciers"]
        assert len(placements) == 1
        assert placements[0]["encours"] == "182400"
        assert placements[0]["etablissement"] == "EXEMPLE VIE"

    def test_l_acceptation_n_ecrase_pas_les_placements_deja_saisis(
        self, client: TestClient, session: SessionSql,
        stockage_lisible, monkeypatch,
    ) -> None:
        """Un relevé décrit UN contrat de plus, pas la totalité du
        patrimoine du client."""
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        personne = make_personne(session)
        session.add(
            FichePatrimoniale(
                personne_id=personne.id,
                donnees={
                    "placementsFinanciers": [
                        {"type": "PEA", "etablissement": "Banque Exemple",
                         "encours": "12000", "dateOuverture": "", "attribution": ""}
                    ]
                },
            )
        )
        session.flush()
        piece = self._releve(session, personne.id, monkeypatch)
        elements = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]

        client.post(
            f"/api/v1/propositions-extraction/{elements[0]['id']}/accepter"
        )

        session.expire_all()
        placements = session.get(FichePatrimoniale, personne.id).donnees[
            "placementsFinanciers"
        ]
        assert len(placements) == 2
        assert {p["type"] for p in placements} == {"PEA", "Assurance-vie"}

    def test_le_meme_releve_relu_ne_double_pas_la_ligne(
        self, client: TestClient, session: SessionSql,
        stockage_lisible, monkeypatch,
    ) -> None:
        """Le même relevé redéposé, ou réanalysé après un OCR, ne doit pas
        faire une deuxième ligne."""
        monkeypatch.setattr(reglages, "mistral_api_key", None)
        personne = make_personne(session)
        piece = self._releve(session, personne.id, monkeypatch)

        premiere = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]
        seconde = client.post(f"/api/v1/pieces/{piece.id}/analyser").json()["elements"]

        assert len(premiere) == 1
        assert len(seconde) == 1  # la même, pas une deuxième


class TestCeQuUnChampNePeutPasDireToutSeul:
    """Deux valeurs justes qui, posées telles quelles dans la fiche,
    y deviennent fausses (constaté sur un dossier de démonstration)."""

    def test_le_cumul_d_un_bulletin_hors_decembre_ne_vise_pas_le_revenu_annuel(self):
        """Le bulletin de juin du dossier de démonstration proposait 26 200
        EUR de revenu annuel à un salarié qui en gagne 52 400. Le contrat le
        disait déjà - « c'est la raison pour laquelle le portail réclame le
        bulletin de décembre » - mais rien ne le vérifiait, et ce chiffre
        commande la capacité d'épargne et le taux d'endettement."""
        juin = mistral_ocr._ajuster(
            "bulletin_salaire",
            {"periode": "2025-06", "net_imposable_cumul_annuel": "26200"},
        )
        assert "net_imposable_cumul_annuel" not in juin
        assert juin[mistral_ocr.CHAMP_CUMUL_PARTIEL] == "26200"

        decembre = mistral_ocr._ajuster(
            "bulletin_salaire",
            {"periode": "2025-12", "net_imposable_cumul_annuel": "52400"},
        )
        assert decembre["net_imposable_cumul_annuel"] == "52400"

    def test_une_periode_non_lue_vaut_hors_decembre(self):
        """Ne pas savoir n'est pas savoir que oui : sans période lue, le
        cumul reste une information."""
        sans_periode = mistral_ocr._ajuster(
            "bulletin_salaire", {"net_imposable_cumul_annuel": "26200"}
        )
        assert mistral_ocr.CHAMP_CUMUL_PARTIEL in sans_periode

    def test_le_type_de_piece_lu_par_le_modele_est_ramene_au_vocabulaire(self):
        """La case de la fiche attend « CNI / Passeport ». Le modèle rend le
        TITRE du document : « CARTE NATIONALE D'IDENTITE » y arrivait tel
        quel, en criant, et cette valeur-là s'écrit d'office."""
        assert mistral_ocr.normaliser_type_piece("CARTE NATIONALE D'IDENTITE") == "CNI"
        assert mistral_ocr.normaliser_type_piece("Passeport biometrique") == "Passeport"
        assert mistral_ocr.normaliser_type_piece("carte de sejour") == "Titre de séjour"

    def test_un_libelle_non_reconnu_ne_se_propose_pas(self):
        """Mieux vaut ne rien proposer qu'écrire dans la case du type une
        phrase qui n'en est pas un."""
        assert mistral_ocr.normaliser_type_piece("document officiel") is None
        assert mistral_ocr.normaliser_type_piece(None) is None
