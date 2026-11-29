"""L'enveloppe de signature : N documents, une demande, un mail par
signataire.

Ce que ces tests tiennent : l'envoi transitionne N documents dans UNE
transaction (un seul non finalisé et rien ne bouge), le conseiller signe
chaque document en premier, le conjoint ne signe que ce qu'on lui a
désigné, les candidats disent la vérité des états, les gestes de lot
(confirmer, refuser, annuler) servent tous les documents, et l'envoi
unitaire d'avant fait une enveloppe d'un document.
"""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import (
    DocumentGenere,
    EnveloppeSignature,
    SignataireDocument,
)
from app.services import cycle_signature, enveloppe_signature, mentions_legales
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from tests.factories import (
    make_fiche_patrimoniale,
    make_foyer,
    make_personne,
    make_utilisateur,
)
from tests.test_rapport_bilan import _bilan_dense

ECHEANCE = (aujourdhui_paris() + timedelta(days=30)).isoformat()
HIER = (aujourdhui_paris() - timedelta(days=1)).isoformat()


@pytest.fixture
def stockage_muet(monkeypatch) -> dict:
    pdfs: dict[uuid.UUID, bytes] = {}
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.enregistrer_pdf",
        lambda document_id, contenu: pdfs.__setitem__(document_id, contenu),
    )
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.lire_pdf",
        lambda document_id: pdfs.get(document_id),
    )
    # Aucun PDF signe rapatrie dans ces tests : la version officielle est la
    # finalisation (`lire_pdf_officiel`).
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.lire_pdf_signe",
        lambda document_id: None,
    )
    return pdfs


@pytest.fixture
def prestataire(monkeypatch) -> dict:
    """Le prestataire bouchonné : il GARDE la demande reçue et les
    annulations. C'est sur elle que se jugent l'ordre des documents et qui
    signe quoi."""
    vus: dict = {"demandes": [], "annulations": []}

    class Faux:
        # `_session` : les appelants (expedier, annuler_enveloppe) ferment
        # la session Yousign après usage, même sur ce faux compte.
        _session = SimpleNamespace(fermer=lambda: None)

        def envoyer(self, demande):
            vus["demandes"].append(demande)
            return "sr_enveloppe"

        def annuler(self, reference):
            vus["annulations"].append(reference)

    # L'annulation passe par le service
    # (`annuler_chez_le_prestataire`) : un seul point à bouchonner.
    monkeypatch.setattr(
        "app.services.enveloppe_signature.service_signature_configure", lambda *_: Faux()
    )
    return vus


@pytest.fixture
def couple(session: SessionSql):
    """Un foyer de deux personnes du CRM, chacune avec son adresse."""
    personne = make_personne(session, prenom="Géraldine", nom="Vasseur")
    personne.email = "geraldine@vasseur.test"
    conjoint = make_personne(session, prenom="Pierre", nom="Vasseur")
    conjoint.email = "pierre@vasseur.test"
    make_foyer(session, personne, conjoint)
    session.commit()
    return personne, conjoint


def _document(client: TestClient, personne_id, type_document: str, finaliser=True) -> str:
    reponse = client.post(
        f"/api/v1/personnes/{personne_id}/documents-reglementaires",
        json={"type": type_document},
    )
    assert reponse.status_code == 201, reponse.text
    document_id = reponse.json()["id"]
    client.patch(
        f"/api/v1/documents-reglementaires/{document_id}",
        json={"contenu_html": f"<p>{type_document}</p>"},
    )
    if finaliser:
        r = client.post(f"/api/v1/documents-reglementaires/{document_id}/finaliser")
        assert r.status_code == 200, r.text
    return document_id


def _corps(personne, conjoint, der_id, second_id, **sur) -> dict:
    return {
        "nom": "Conformité client - Géraldine VASSEUR",
        "expire_le": ECHEANCE,
        "signataires": [
            {"personne_id": str(personne.id), "nom": "Géraldine VASSEUR",
             "email": "geraldine@vasseur.test"},
            {"personne_id": str(conjoint.id), "nom": "Pierre VASSEUR",
             "email": "pierre@vasseur.test"},
        ],
        "documents": [
            # Le conjoint signe le DER, pas le second document.
            {"document_id": der_id,
             "signataires": [str(personne.id), str(conjoint.id)]},
            {"document_id": second_id, "signataires": [str(personne.id)]},
        ],
        **sur,
    }


def _signataires(session, document_id) -> list[SignataireDocument]:
    return cycle_signature.signataires_de(session, uuid.UUID(document_id))


def test_la_resolution_rend_le_service_du_compte_ou_rien(session, utilisateur_dev, monkeypatch):
    from datetime import datetime, timezone

    from app.models.compte_signature import CompteSignature
    from app.services import chiffrement
    from app.services.signature_electronique import service_signature_configure
    from app.services.signature_yousign import ServiceYousign
    from tests.faux_yousign import FauxYousign, brancher

    brancher(monkeypatch, FauxYousign())
    cabinet = mentions_legales.cabinet_de(session, utilisateur_dev)
    assert service_signature_configure(session, None) is None
    assert service_signature_configure(session, cabinet.id) is None
    maintenant = datetime.now(timezone.utc)
    session.add(CompteSignature(
        cabinet_id=cabinet.id, email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
        jeton_webhook="j", consentement_le=maintenant, dernier_controle_le=maintenant,
    ))
    session.flush()
    assert isinstance(service_signature_configure(session, cabinet.id), ServiceYousign)


def test_la_resolution_refuse_un_compte_a_reconnecter(session, utilisateur_dev, monkeypatch):
    """Un compte `a_reconnecter` ne doit plus être utilisé pour émettre :
    `service_signature_configure` rend `None` sans même
    tenter une connexion - ses accès sont déjà connus refusés."""
    from datetime import datetime, timezone

    from app.models.compte_signature import CompteSignature
    from app.services import chiffrement, signature_yousign
    from app.services.signature_electronique import service_signature_configure

    def _interdit(*_a, **_kw):
        raise AssertionError("aucune connexion Yousign attendue pour un compte a_reconnecter")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _interdit)
    cabinet = mentions_legales.cabinet_de(session, utilisateur_dev)
    maintenant = datetime.now(timezone.utc)
    session.add(CompteSignature(
        cabinet_id=cabinet.id, email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
        jeton_webhook="j", consentement_le=maintenant, dernier_controle_le=maintenant,
        etat="a_reconnecter",
    ))
    session.flush()
    assert service_signature_configure(session, cabinet.id) is None


def test_l_envoi_d_enveloppe_avec_un_compte_a_reconnecter_porte_son_signal(
    client: TestClient, session: SessionSql, couple, stockage_muet: dict, monkeypatch,
) -> None:
    """Même repli côté enveloppe que côté envoi unitaire
    (`test_cycle_signature.py`) : le signal distingue « pas de compte » de
    « compte cassé »."""
    from datetime import datetime, timezone

    from tests.socle import ID_CABINET_DEV
    from app.models.compte_signature import CompteSignature
    from app.services import chiffrement, signature_yousign

    def _interdit(*_a, **_kw):
        raise AssertionError("aucune connexion Yousign attendue pour un compte a_reconnecter")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _interdit)
    maintenant = datetime.now(timezone.utc)
    session.add(CompteSignature(
        cabinet_id=ID_CABINET_DEV, email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
        jeton_webhook="j", consentement_le=maintenant, dernier_controle_le=maintenant,
        etat="a_reconnecter",
    ))
    session.flush()

    personne, conjoint = couple
    der = _document(client, personne.id, "der")
    lcb = _document(client, personne.id, "rapport_lcb_ft")
    r = client.post(
        f"/api/v1/personnes/{personne.id}/enveloppes-signature",
        json=_corps(personne, conjoint, der, lcb),
    )
    assert r.status_code == 201, r.text
    corps = r.json()
    assert corps["signature_electronique"] == enveloppe_signature.SIGNAL_A_RECONNECTER
    assert corps["statut"] == "envoyee"
    assert corps["reference_signature_externe"] is None


class TestEnvoi:
    def test_n_documents_une_demande_le_conseiller_devant(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")

        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb),
        )
        assert r.status_code == 201, r.text
        corps = r.json()
        assert corps["signature_electronique"] == enveloppe_signature.SIGNAL_NON_CONFIGURE
        assert corps["statut"] == "envoyee"
        assert corps["reference_signature_externe"] == "sr_enveloppe"
        assert [d["type"] for d in corps["documents"]] == ["der", "rapport_lcb_ft"]
        assert all(d["statut"] == "envoye_signature" for d in corps["documents"])

        # Le conseiller en premier sur CHAQUE document, puis les clients
        # désignés : le conjoint sur le DER seulement.
        session.expire_all()
        noms_der = [s.nom for s in _signataires(session, der)]
        noms_lcb = [s.nom for s in _signataires(session, lcb)]
        conseiller = nom_affichage_py(utilisateur_dev.prenom, utilisateur_dev.nom)
        assert noms_der == [conseiller, "Géraldine VASSEUR", "Pierre VASSEUR"]
        assert noms_lcb == [conseiller, "Géraldine VASSEUR"]
        assert _signataires(session, der)[0].ordre == 0
        # L'échéance de l'enveloppe est celle de chaque document : les
        # relances et retards existants continuent de marcher.
        for document_id in (der, lcb):
            doc = session.get(DocumentGenere, uuid.UUID(document_id))
            assert doc.date_limite_signature.isoformat() == ECHEANCE
            assert doc.reference_signature_externe is None

        # UNE demande, N documents dans l'ordre, les e-mails par document.
        [demande] = prestataire["demandes"]
        assert demande.nom == "Conformité client - Géraldine VASSEUR"
        assert demande.expire_le.isoformat() == ECHEANCE
        assert demande.cabinet_id == mentions_legales.cabinet_de(session, utilisateur_dev).id
        assert [d.document_id for d in demande.documents] == [
            uuid.UUID(der), uuid.UUID(lcb)
        ]
        assert [nom for nom, _ in demande.signataires][0] == conseiller
        assert "pierre@vasseur.test" in demande.documents[0].signataires
        assert "pierre@vasseur.test" not in demande.documents[1].signataires
        # L'union des signataires, « n sur m documents ».
        par_nom = {s["nom"]: s for s in corps["signataires"]}
        assert par_nom["Pierre VASSEUR"]["documents"] == 1
        assert par_nom["Géraldine VASSEUR"]["documents"] == 2
        assert par_nom[conseiller]["documents"] == 2

    def test_un_document_non_finalise_retient_toute_l_enveloppe(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft", finaliser=False)

        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb),
        )
        assert r.status_code == 409, r.text
        erreur = r.json()["erreur"]
        assert erreur["code"] == "documents_non_finalises"
        assert erreur["details"]["documents"] == [
            {"document_id": lcb, "type": "rapport_lcb_ft", "statut": "brouillon"}
        ]
        # RIEN ne bouge : ni le DER finalisé, ni une enveloppe. Compté sur
        # CETTE personne : la base de dev porte celles de `seed_complet`.
        session.expire_all()
        assert session.get(DocumentGenere, uuid.UUID(der)).statut == "finalise"
        assert session.execute(
            sa.select(sa.func.count(EnveloppeSignature.id)).where(
                EnveloppeSignature.personne_id == personne.id
            )
        ).scalar_one() == 0
        assert prestataire["demandes"] == []

    @pytest.mark.parametrize("actif, attendu", [(True, 422), (False, 201)])
    def test_un_client_qui_signe_avec_l_adresse_d_un_utilisateur_du_cabinet_422(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev, actif, attendu
    ):
        """Une signature du client faite depuis
        l'adresse d'un collègue n'en est pas une. Casse et espaces ignorés ;
        un utilisateur inactif ne retient rien."""
        personne, conjoint = couple
        collegue = make_utilisateur(
            session, mentions_legales.cabinet_de(session, utilisateur_dev),
            nom="Mercier", prenom="Claude", actif=actif,
        )
        collegue.email = "Claude.Mercier@Cabinet.test"
        session.commit()
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        corps = _corps(personne, conjoint, der, lcb)
        corps["signataires"][1]["email"] = "  claude.mercier@cabinet.TEST "

        r = client.post(f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps)

        assert r.status_code == attendu, r.text
        if attendu == 201:
            return
        erreur = r.json()["erreur"]
        assert erreur["code"] == "signataire_adresse_du_cabinet"
        assert "Pierre VASSEUR" in erreur["message"]
        # La garde refuse aussi l'adresse de contact et de réclamation : le
        # message dit « une adresse du cabinet », pas « un utilisateur ».
        assert "est une adresse du cabinet" in erreur["message"]
        session.expire_all()
        assert session.get(DocumentGenere, uuid.UUID(der)).statut == "finalise"
        assert session.execute(
            sa.select(sa.func.count(EnveloppeSignature.id)).where(
                EnveloppeSignature.personne_id == personne.id
            )
        ).scalar_one() == 0
        assert prestataire["demandes"] == []

    @pytest.mark.parametrize("avec_parent, attendu", [(False, 422), (True, 201)])
    def test_un_mineur_ne_signe_pas_seul(
        self, client, session, couple, stockage_muet, prestataire, avec_parent, attendu
    ):
        """C. civ. art. 382
        et 414) : un document signé par un enfant de 12 ans seul est refusé,
        rien n'est écrit ; avec un parent parmi ses signataires, il part."""
        personne, conjoint = couple
        personne.date_naissance = aujourdhui_paris().replace(year=aujourdhui_paris().year - 12, day=1)
        session.commit()
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        corps = _corps(personne, conjoint, der, lcb)
        if avec_parent:
            corps["documents"][1]["signataires"] = [str(personne.id), str(conjoint.id)]

        r = client.post(f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps)

        assert r.status_code == attendu, r.text
        if attendu == 201:
            return
        assert r.json()["erreur"]["code"] == "signataire_mineur"
        session.expire_all()
        assert session.execute(
            sa.select(sa.func.count(EnveloppeSignature.id)).where(
                EnveloppeSignature.personne_id == personne.id
            )
        ).scalar_one() == 0
        assert prestataire["demandes"] == []

    @pytest.mark.parametrize(
        "case, seul, attendu",
        [
            ("sousCuratelle", True, 422),
            ("sousCuratelle", False, 201),
            ("sousTutelle", True, 422),
            ("habilitationFamiliale", False, 201),
        ],
    )
    def test_un_majeur_protege_ne_signe_pas_seul(
        self, client, session, couple, stockage_muet, prestataire, case, seul, attendu
    ):
        """C. civ. art. 467, 473,
        494-1) : sous curatelle, seul = 422 ; sous tutelle ou habilitation
        familiale, sans autre adulte = 422."""
        personne, conjoint = couple
        make_fiche_patrimoniale(session, personne, {"personne1": {case: True}})
        session.commit()
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        corps = _corps(personne, conjoint, der, lcb)
        if not seul:
            # Le second document aussi signé par le conjoint.
            corps["documents"][1]["signataires"] = [str(personne.id), str(conjoint.id)]

        r = client.post(f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps)

        assert r.status_code == attendu, r.text
        if attendu == 422:
            assert r.json()["erreur"]["code"] == "signataire_protege"
            assert prestataire["demandes"] == []

    def test_un_signataire_de_document_hors_enveloppe_422(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        corps = _corps(personne, conjoint, der, der)
        corps["documents"] = [
            {"document_id": der, "signataires": [str(uuid.uuid4())]}
        ]
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps
        )
        assert r.status_code == 422

    def test_avec_un_compte_l_envoi_ne_porte_aucun_signal(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        from datetime import datetime, timezone

        from app.models.compte_signature import CompteSignature
        from app.services import chiffrement

        maintenant = datetime.now(timezone.utc)
        session.add(CompteSignature(
            cabinet_id=mentions_legales.cabinet_de(session, utilisateur_dev).id,
            email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
            mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
            jeton_webhook="j", consentement_le=maintenant, dernier_controle_le=maintenant,
        ))
        session.flush()
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb),
        )
        assert r.status_code == 201, r.text
        assert r.json()["signature_electronique"] is None


class TestEnvoiGroupe:
    """DER + lettre de mission + bilan en UNE enveloppe, le client signe UNE
    fois (une demande, un mail par signataire) ; nom, date de validité et
    sélection saisis, persistés, relus."""

    def _der_lettre_bilan(self, client, session, couple) -> tuple[str, str, str]:
        personne, _ = couple
        make_fiche_patrimoniale(session, personne, _bilan_dense())
        session.commit()
        der = _document(client, personne.id, "der")
        lettre = _document(client, personne.id, "lettre_mission")
        # Le bilan se COMPOSE depuis la fiche, puis se finalise.
        r = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "bilan_patrimonial"},
        )
        assert r.status_code == 201, r.text
        bilan = r.json()["id"]
        r = client.post(f"/api/v1/documents-reglementaires/{bilan}/finaliser")
        assert r.status_code == 200, r.text
        return der, lettre, bilan

    def test_der_lettre_et_bilan_partent_en_une_demande_le_client_signe_une_fois(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        personne, conjoint = couple
        der, lettre, bilan = self._der_lettre_bilan(client, session, couple)
        # Les candidats sont PRÊTS : l'enveloppe les lit tels quels,
        # sans que rien ne se recopie.
        r = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        )
        # Le DER du conjoint est une ligne de plus (un DER par personne) :
        # on lit ici celles de la personne.
        etats = {
            a["type"]: a for a in r.json()["attendus"]
            if a["personne_id"] == str(personne.id)
        }
        assert (etats["der"]["etat"], etats["der"]["document_id"]) == ("pret", der)
        assert lettre in [a["document_id"] for a in r.json()["autres"]]
        assert (etats["bilan_patrimonial"]["etat"], etats["bilan_patrimonial"]["document_id"]) == ("pret", bilan)

        corps = _corps(personne, conjoint, der, lettre)
        corps["documents"] = [
            {"document_id": d, "signataires": [str(personne.id), str(conjoint.id)]}
            for d in (der, lettre, bilan)
        ]
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps
        )
        assert r.status_code == 201, r.text
        assert [d["type"] for d in r.json()["documents"]] == ["der", "lettre_mission", "bilan_patrimonial"]

        # UNE demande chez le prestataire, trois documents dedans.
        [demande] = prestataire["demandes"]
        assert len(demande.documents) == 3
        # UN mail par signataire, pas un par document : chaque personne
        # figure UNE fois dans la demande, et signe les trois d'un coup.
        conseiller = nom_affichage_py(utilisateur_dev.prenom, utilisateur_dev.nom)
        assert [nom for nom, _ in demande.signataires] == [
            conseiller, "Géraldine VASSEUR", "Pierre VASSEUR"
        ]
        for document in demande.documents:
            assert document.signataires == (
                utilisateur_dev.email.lower(), "geraldine@vasseur.test", "pierre@vasseur.test"
            )
        # Le compteur « n sur m » de l'enveloppe : chacun a trois documents.
        assert {s["documents"] for s in r.json()["signataires"]} == {3}

    def test_le_der_du_conjoint_se_nomme_sur_la_carte(
        self, client, session, couple, stockage_muet, prestataire
    ):
        """L'assistant nomme « DER · Maud TELLIER » : la carte de l'enveloppe
        en cours ne doit pas afficher deux fois « Document d'entrée en
        relation (DER) ». Le document d'un AUTRE
        membre que la personne de l'enveloppe porte son nom, comme dans
        l'assistant."""
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        der_conjoint = _document(client, conjoint.id, "der")
        corps = _corps(personne, conjoint, der, der_conjoint)
        r = client.post(f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps)
        assert r.status_code == 201, r.text
        libelles = [d["libelle"] for d in r.json()["documents"]]
        assert libelles == [
            "Document d'entrée en relation (DER)",
            "Document d'entrée en relation (DER) · Pierre VASSEUR",
        ]

    def test_le_nom_l_echeance_et_la_selection_se_persistent_et_se_relisent(
        self, client, session, couple, stockage_muet, prestataire
    ):
        """Trois documents prêts, DEUX cochés dans un ordre choisi, un
        nom et une date saisis. Tout est en base (enveloppe_signature,
        enveloppe_document) et tout revient par GET, dans le même ordre."""
        personne, conjoint = couple
        der, kyc, bilan = self._der_lettre_bilan(client, session, couple)

        corps = _corps(personne, conjoint, bilan, der, nom="Dossier VASSEUR - rentrée 2026",
                       expire_le=ECHEANCE)
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps
        )
        assert r.status_code == 201, r.text
        enveloppe_id = r.json()["id"]

        session.expire_all()
        enveloppe = session.get(EnveloppeSignature, uuid.UUID(enveloppe_id))
        assert enveloppe.nom == "Dossier VASSEUR - rentrée 2026"
        assert enveloppe.expire_le.isoformat() == ECHEANCE
        liens = sorted(enveloppe.documents, key=lambda lien: lien.ordre)
        assert [(str(lien.document_genere_id), lien.ordre) for lien in liens] == [
            (bilan, 0), (der, 1)
        ]
        # Le troisième document, non coché, n'a pas bougé.
        assert session.get(DocumentGenere, uuid.UUID(kyc)).statut == "finalise"

        for chemin in (f"/api/v1/personnes/{personne.id}/enveloppes-signature",):
            lu = client.get(chemin).json()
            if "elements" in lu:
                [lu] = lu["elements"]
            assert lu["nom"] == "Dossier VASSEUR - rentrée 2026"
            assert lu["expire_le"] == ECHEANCE
            assert [(d["document_id"], d["ordre"]) for d in lu["documents"]] == [
                (bilan, 0), (der, 1)
            ]
            # « Qui signe quoi » se relit aussi : le conjoint sur le bilan
            # seulement, comme le corps l'a désigné (conseiller devant).
            signataires = {
                d["document_id"]: [s["nom"] for s in d["signataires"]][1:]
                for d in lu["documents"]
            }
            assert signataires[bilan] == ["Géraldine VASSEUR", "Pierre VASSEUR"]
            assert signataires[der] == ["Géraldine VASSEUR"]


class TestLesTroisEtapesDUnDocument:
    """Trois états distincts : généré = prêt, envoyé pour signature = envoyé,
    signé = signé.

    LE TEST VIT ICI ET PAS SEULEMENT AU FRONT : celui du front monte des
    candidats fabriqués à la main, il ne peut pas voir que le SERVEUR faisait
    retomber `envoye_signature` et `signe` sur un même « parti » - et c'était
    précisément là que l'étape se perdait. Vérifié en cassant : la table
    remise à l'ancien état laisse le front vert et rougit ici."""

    @pytest.mark.parametrize(
        ("statut", "attendu"),
        [
            ("brouillon", "a_finaliser"),
            ("finalise", "pret"),
            ("envoye_signature", "parti"),
            ("signe", "signe"),
            ("refuse", "refuse"),
        ],
    )
    def test_chaque_statut_a_son_etat(self, statut: str, attendu: str) -> None:
        document = SimpleNamespace(statut=statut)
        etat, _motif = enveloppe_signature._etat_du_document(document)
        assert etat == attendu

    def test_signe_et_envoye_ne_se_confondent_plus(self) -> None:
        """Le défaut exact de la capture : un document SIGNÉ s'affichait
        « Envoyé en signature », et l'étape franchie ne se voyait nulle part."""
        envoye, _ = enveloppe_signature._etat_du_document(
            SimpleNamespace(statut="envoye_signature")
        )
        signe, _ = enveloppe_signature._etat_du_document(
            SimpleNamespace(statut="signe")
        )
        assert envoye != signe

    def test_un_document_absent_reste_a_generer(self) -> None:
        assert enveloppe_signature._etat_du_document(None)[0] == "a_generer"


class TestCandidats:
    def test_la_famille_client_dit_l_etat_de_chaque_attendu(
        self, client, session, couple, stockage_muet, utilisateur_dev
    ):
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        lettre = _document(client, personne.id, "lettre_mission")

        r = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        )
        assert r.status_code == 200, r.text
        corps = r.json()
        etats = {a["type"]: a for a in corps["attendus"] if a["personne_id"] == str(personne.id)}
        assert list(etats) == ["der", "bilan_patrimonial"]
        assert etats["der"]["etat"] == "pret"
        assert etats["der"]["document_id"] == der
        # Fiche jamais remplie : « Générer » ferait un bilan à zéro partout,
        # que la garde `bilan_vide` refuserait d'envoyer.
        assert etats["bilan_patrimonial"]["etat"] == "a_faire"
        # La lettre de mission finalisée se propose parmi les autres.
        assert lettre in [a["document_id"] for a in corps["autres"]]
        # Le rapport LCB-FT finalisé n'est ni attendu, ni proposé dessous :
        # un contrôle interne ne part pas chez le client.
        assert lcb not in [a["document_id"] for a in corps["autres"]]
        # Les deux membres du foyer, et le conseiller.
        assert [s["role"] for s in corps["signataires_possibles"]] == ["client", "conjoint"]
        assert corps["signataires_possibles"][1]["email"] == "pierre@vasseur.test"
        assert corps["conseiller"]["nom"] == nom_affichage_py(utilisateur_dev.prenom, utilisateur_dev.nom)
        assert corps["nom_propose"].startswith("Conformité client - Géraldine VASSEUR")

    def test_un_der_brouillon_est_a_finaliser_un_refuse_a_refaire(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, conjoint = couple
        der = _document(client, personne.id, "der", finaliser=False)
        r = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats"
        )
        etats = {a["type"]: a for a in r.json()["attendus"] if a["personne_id"] == str(personne.id)}
        assert etats["der"]["etat"] == "a_finaliser"
        # Finalisé, envoyé, refusé : à refaire.
        client.post(f"/api/v1/documents-reglementaires/{der}/finaliser")
        client.post(f"/api/v1/documents-reglementaires/{der}/signature/envoyer")
        client.post(f"/api/v1/documents-reglementaires/{der}/signature/refuser")
        r = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats"
        )
        etats = {a["type"]: a for a in r.json()["attendus"] if a["personne_id"] == str(personne.id)}
        assert etats["der"]["etat"] == "refuse"


class TestGardeBilanVide:
    """UN BILAN VIDE NE PART PAS EN SIGNATURE.

    Sur un dossier au bilan jamais rempli, sans garde, « Envoyer en
    signature » passerait, et le PDF que le client signe « lu et
    approuvé » porterait Patrimoine net 0 EUR, Revenus 0 EUR et un tiret
    partout - alors que son paragraphe d'engagement dit que ces informations
    fondent le conseil délivré. Même porte que le LCB-FT : l'ENVOI, pas la
    génération (un brouillon d'essai reste
    possible). « Vide » est la lecture déjà établie du repo :
    `bilan_foyer.bilan_commun_rempli` sur le bilan TEL QUE L'ÉCRAN LE MONTRE
    (`lire_bilan`), jamais un critère inventé ici."""

    def test_un_bilan_vide_retient_l_envoi(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, _ = couple
        bilan = _document(client, personne.id, "bilan_patrimonial")
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json={
                "nom": "Conformité client - Géraldine VASSEUR",
                "expire_le": None,
                "proposition_id": None,
                "signataires": [{"personne_id": str(personne.id),
                                 "nom": "Géraldine VASSEUR",
                                 "email": "geraldine@vasseur.test"}],
                "documents": [{"document_id": bilan,
                               "signataires": [str(personne.id)]}],
            },
        )
        assert r.status_code == 409, r.text
        erreur = r.json()["erreur"]
        assert erreur["code"] == "bilan_vide"
        # Le message dit le geste qui reste, pas seulement le refus.
        assert "fiche patrimoniale" in erreur["message"]
        # RIEN ne bouge : ni le document, ni une enveloppe, ni le prestataire.
        session.expire_all()
        assert session.get(DocumentGenere, uuid.UUID(bilan)).statut == "finalise"
        # Compté sur CE dossier : la base de dev porte d'autres enveloppes.
        assert session.execute(
            sa.select(sa.func.count(EnveloppeSignature.id)).where(
                EnveloppeSignature.personne_id == personne.id
            )
        ).scalar_one() == 0
        assert prestataire["demandes"] == []

    def test_l_envoi_unitaire_est_retenu_de_la_meme_facon(
        self, client, session, couple, stockage_muet, prestataire
    ):
        """La même garde vit dans le service : le chemin unitaire
        ne la contourne pas."""
        personne, _ = couple
        bilan = _document(client, personne.id, "bilan_patrimonial")
        r = client.post(
            f"/api/v1/documents-reglementaires/{bilan}/signature/envoyer"
        )
        assert r.status_code == 409, r.text
        assert r.json()["erreur"]["code"] == "bilan_vide"

    def test_un_bilan_rempli_part(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, _ = couple
        make_fiche_patrimoniale(session, personne, _bilan_dense())
        session.commit()
        bilan = _document(client, personne.id, "bilan_patrimonial")
        r = client.post(
            f"/api/v1/documents-reglementaires/{bilan}/signature/envoyer"
        )
        assert r.status_code == 200, r.text

    def test_la_ligne_candidats_annonce_le_bilan_vide(
        self, client, session, couple, stockage_muet
    ):
        """Le wizard le dit AVANT le clic, comme la fiche cabinet le fait
        pour le DER : état `a_faire` et motif, document généré ou pas."""
        personne, _ = couple

        def ligne_bilan() -> dict:
            r = client.get(
                f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
                )
            assert r.status_code == 200, r.text
            [ligne] = [
                a for a in r.json()["attendus"]
                if a["type"] == "bilan_patrimonial"
            ]
            return ligne

        # Sans document : la ligne ne promet pas « Générer », elle envoie
        # remplir la fiche.
        ligne = ligne_bilan()
        assert ligne["etat"] == "a_faire"
        assert "fiche patrimoniale" in ligne["motif"]

        # Document finalisé sur un bilan resté vide : pas
        # « pret », l'envoi refuserait.
        bilan = _document(client, personne.id, "bilan_patrimonial")
        ligne = ligne_bilan()
        assert ligne["etat"] == "a_faire"
        assert ligne["document_id"] == bilan
        assert "fiche patrimoniale" in ligne["motif"]

        # La fiche remplie libère la ligne : l'état redevient celui du
        # document.
        make_fiche_patrimoniale(session, personne, _bilan_dense())
        session.commit()
        ligne = ligne_bilan()
        assert ligne["etat"] == "pret"
        assert ligne["motif"] is None


class TestGestesDeLot:
    def _envoyer(self, client, couple, der, lcb) -> str:
        personne, conjoint = couple
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb),
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def test_confirmer_signe_tout_et_clot_l_enveloppe(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, _ = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        enveloppe_id = self._envoyer(client, couple, der, lcb)
        r = client.post(
            f"/api/v1/enveloppes-signature/{enveloppe_id}/confirmer",
            json={"date_signature": aujourdhui_paris().isoformat()},
        )
        assert r.status_code == 200, r.text
        assert r.json()["statut"] == "signee"
        assert all(d["statut"] == "signe" for d in r.json()["documents"])
        assert all(
            s["signes"] == s["documents"] for s in r.json()["signataires"]
        )

    def test_annuler_remet_finalise_et_annule_chez_le_prestataire(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, _ = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        enveloppe_id = self._envoyer(client, couple, der, lcb)
        r = client.post(f"/api/v1/enveloppes-signature/{enveloppe_id}/annuler")
        assert r.status_code == 200, r.text
        assert r.json()["statut"] == "annulee"
        session.expire_all()
        for document_id in (der, lcb):
            doc = session.get(DocumentGenere, uuid.UUID(document_id))
            assert doc.statut == "finalise"
            assert doc.date_limite_signature is None
            assert _signataires(session, document_id) == []
        assert prestataire["annulations"] == ["sr_enveloppe"]
        # Le document annulé peut repartir : une seconde enveloppe.
        assert self._envoyer(client, couple, der, lcb) != enveloppe_id

class TestEnvoiUnitaire:
    def test_l_envoi_d_un_document_fait_une_enveloppe_d_un_document(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        personne, _ = couple
        der = _document(client, personne.id, "der")
        r = client.post(
            f"/api/v1/documents-reglementaires/{der}/signature/envoyer",
            json={"date_limite": ECHEANCE},
        )
        assert r.status_code == 200, r.text
        # Le conseiller DEVANT, même sur un DER.
        conseiller = nom_affichage_py(utilisateur_dev.prenom, utilisateur_dev.nom)
        assert [s["nom"] for s in r.json()["signataires"]] == [conseiller, "Géraldine VASSEUR"]
        r = client.get(f"/api/v1/personnes/{personne.id}/enveloppes-signature")
        [enveloppe] = r.json()["elements"]
        # « DER » et plus « EER » : c'est le
        # nom que le CLIENT lit dans l'objet de son mail de signature.
        assert enveloppe["nom"] == "Document d'entrée en relation (DER)"
        assert [d["document_id"] for d in enveloppe["documents"]] == [der]
        assert enveloppe["reference_signature_externe"] == "sr_enveloppe"

    def test_un_brouillon_ne_part_pas_statut_invalide(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, _ = couple
        der = _document(client, personne.id, "der", finaliser=False)
        r = client.post(f"/api/v1/documents-reglementaires/{der}/signature/envoyer")
        assert r.status_code == 409
        assert r.json()["erreur"]["code"] == "statut_invalide"


class TestUnDerParPersonne:
    """Un DER par personne. L'enveloppe est
    celle du foyer ; chaque membre a son DER, composé depuis sa fiche, signé
    par lui."""

    def test_le_conjoint_a_sa_ligne_de_der_et_elle_part_dans_la_meme_enveloppe(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        personne, conjoint = couple
        r = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        )
        assert r.status_code == 200, r.text
        ders = [a for a in r.json()["attendus"] if a["type"] == "der"]
        assert [a["personne_id"] for a in ders] == [str(personne.id), str(conjoint.id)]
        assert ders[1]["etat"] == "a_generer"
        assert "Pierre VASSEUR" in ders[1]["libelle"]

        # Le sien se génère dans SON dossier ; les deux partent ensemble,
        # chacun signé par sa personne.
        der = _document(client, personne.id, "der")
        der_conjoint = _document(client, conjoint.id, "der")
        r = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        )
        ders = {a["personne_id"]: a for a in r.json()["attendus"] if a["type"] == "der"}
        assert ders[str(conjoint.id)]["etat"] == "pret"
        assert ders[str(conjoint.id)]["document_id"] == der_conjoint

        corps = _corps(personne, conjoint, der, der_conjoint)
        corps["documents"] = [
            {"document_id": der, "signataires": [str(personne.id)]},
            {"document_id": der_conjoint, "signataires": [str(conjoint.id)]},
        ]
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps
        )
        assert r.status_code == 201, r.text
        assert [d["type"] for d in r.json()["documents"]] == ["der", "der"]
        assert [s.personne_id for s in _signataires(session, der_conjoint)
                if s.personne_id is not None] == [conjoint.id]

    def test_le_document_d_un_conjoint_hors_der_ne_passe_pas(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        """Seul le DER d'un membre du foyer entre dans l'enveloppe de la
        personne : le reste de son dossier lui reste propre."""
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        lcb_conjoint = _document(client, conjoint.id, "rapport_lcb_ft")
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb_conjoint),
        )
        assert r.status_code == 422, r.text
        assert lcb_conjoint in r.json()["erreur"]["details"]["documents"]


class TestParcoursConformite:
    """Ce que l'enveloppe ne doit ni laisser passer ni écrire de travers."""

    @pytest.mark.parametrize("jours", [-1, 0])
    def test_une_validite_deja_passee_ou_du_jour_est_refusee(
        self, client, session, couple, stockage_muet, prestataire, jours
    ):
        """Une enveloppe « valable jusqu'au 01/01/2020 » serait en retard dès
        sa création. Une échéance se pose dans l'avenir."""
        personne, conjoint = couple
        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        echeance = (aujourdhui_paris() + timedelta(days=jours)).isoformat()
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb, expire_le=echeance),
        )
        assert r.status_code == 422, r.text
        erreur = r.json()["erreur"]
        assert erreur["code"] == "champs_invalides"
        assert "expire_le" in erreur["details"]
        session.expire_all()
        assert session.get(DocumentGenere, uuid.UUID(der)).statut == "finalise"
        assert prestataire["demandes"] == []

    def test_le_conseiller_s_ecrit_prenom_nom_en_capitales(
        self, client, session, couple, stockage_muet, prestataire, utilisateur_dev
    ):
        """Pas de « Claire Morel » dans l'assistant et les signataires et
        « Claire MOREL » partout ailleurs. Une seule écriture du nom."""
        personne, conjoint = couple
        utilisateur_dev.nom = utilisateur_dev.nom.capitalize()
        session.commit()
        attendu = f"{utilisateur_dev.prenom} {utilisateur_dev.nom.upper()}"

        lu = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        ).json()
        assert lu["conseiller"]["nom"] == attendu

        der = _document(client, personne.id, "der")
        lcb = _document(client, personne.id, "rapport_lcb_ft")
        r = client.post(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature",
            json=_corps(personne, conjoint, der, lcb),
        )
        assert r.status_code == 201, r.text
        session.expire_all()
        assert _signataires(session, der)[0].nom == attendu
        assert attendu in {s["nom"] for s in r.json()["signataires"]}


class TestUnSeulBilanParFoyer:
    """Le bilan du foyer finalisé depuis la fiche de Karine, la fiche de
    Martin ne doit pas dire « Bilan patrimonial · Générer » ni créer au clic
    un second bilan finalisé, divergent, sous la même signature. Le bilan
    est commun au foyer : la fiche du
    conjoint montre le bilan existant et ne peut pas en créer un second."""

    def _bilan_du_foyer(self, client, session, couple) -> str:
        personne, _ = couple
        make_fiche_patrimoniale(session, personne, _bilan_dense())
        session.commit()
        return _document(client, personne.id, "bilan_patrimonial")

    def test_le_conjoint_ne_cree_pas_un_second_bilan(
        self, client, session, couple, stockage_muet
    ):
        _, conjoint = couple
        bilan = self._bilan_du_foyer(client, session, couple)

        r = client.post(
            f"/api/v1/personnes/{conjoint.id}/documents-reglementaires",
            json={"type": "bilan_patrimonial"},
        )

        # Sans `r.text` : un bilan composé pèse 580 Ko de HTML.
        assert r.status_code == 409
        assert r.json()["erreur"]["code"] == "document_actif_existant"
        assert r.json()["erreur"]["details"]["document_id"] == bilan

    def test_la_fiche_du_conjoint_montre_le_bilan_du_foyer(
        self, client, session, couple, stockage_muet, prestataire
    ):
        personne, conjoint = couple
        bilan = self._bilan_du_foyer(client, session, couple)
        base = f"/api/v1/personnes/{conjoint.id}"

        elements = client.get(f"{base}/documents-reglementaires").json()["elements"]
        assert [e["id"] for e in elements if e["type"] == "bilan_patrimonial"] == [bilan]

        r = client.get(f"{base}/enveloppes-signature/candidats", params={"famille": "client"})
        [ligne] = [a for a in r.json()["attendus"] if a["type"] == "bilan_patrimonial"]
        assert (ligne["etat"], ligne["document_id"]) == ("pret", bilan)

        # Et il part depuis cette fiche, signé par les deux.
        r = client.post(f"{base}/enveloppes-signature", json={
            "nom": "Conformité client - Pierre VASSEUR",
            "expire_le": ECHEANCE,
            "proposition_id": None,
            "signataires": [
                {"personne_id": str(conjoint.id), "nom": "Pierre VASSEUR",
                 "email": "pierre@vasseur.test"},
                {"personne_id": str(personne.id), "nom": "Géraldine VASSEUR",
                 "email": "geraldine@vasseur.test"},
            ],
            "documents": [{"document_id": bilan,
                           "signataires": [str(conjoint.id), str(personne.id)]}],
        })
        assert r.status_code == 201, r.text

    def test_un_seul_bilan_se_propose_a_l_enveloppe(
        self, client, session, couple, stockage_muet
    ):
        """Deux bilans finalisés du même foyer (créés avant la garde) ne se
        proposent pas tous les deux, l'attendu et l'autre en « autres ».
        Seul l'attendu du foyer se propose."""
        personne, conjoint = couple
        make_fiche_patrimoniale(session, personne, _bilan_dense())
        session.commit()
        bilan = _document(client, personne.id, "bilan_patrimonial")
        # Le doublon d'avant la garde, posé en base comme il l'a été.
        session.add(DocumentGenere(
            personne_id=conjoint.id, type="bilan_patrimonial",
            contenu_html="<p>Ancien bilan</p>", statut="finalise",
            genere_le=datetime(2026, 9, 1, tzinfo=timezone.utc),
        ))
        session.commit()

        corps = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        ).json()

        proposes = [
            a["document_id"] for a in corps["attendus"] + corps["autres"]
            if a["type"] == "bilan_patrimonial"
        ]
        assert proposes == [bilan]

    def test_la_garde_entre_membres_verrouille_le_foyer(
        self, client, session, couple, stockage_muet, monkeypatch
    ):
        """Deux POST simultanés depuis les deux fiches passaient tous les
        deux la lecture : la garde prend un verrou consultatif sur le foyer
        AVANT de lire, relâché au commit."""
        import app.services.reglementaire as reglementaire

        personne, _ = couple
        make_fiche_patrimoniale(session, personne, _bilan_dense())
        session.commit()
        vus: list[str] = []
        lire = reglementaire.refuser_doublon_actif

        def espion(sess, *args, **kwargs):
            vus.append("lecture")
            return lire(sess, *args, **kwargs)

        verrou = reglementaire._verrouiller_le_foyer

        def espion_verrou(sess, foyer_id):
            vus.append(f"verrou {foyer_id}")
            return verrou(sess, foyer_id)

        monkeypatch.setattr(reglementaire, "refuser_doublon_actif", espion)
        monkeypatch.setattr(reglementaire, "_verrouiller_le_foyer", espion_verrou)

        _document(client, personne.id, "bilan_patrimonial")

        assert vus[0] == f"verrou {personne.foyer_id}"
        assert "lecture" in vus[1:]


class TestLcbftHorsEnveloppe:
    """Un contrôle LCB-FT ne se propose jamais
    dans une enveloppe client."""


    def test_un_controle_lcbft_ne_se_propose_jamais_a_l_enveloppe_client(
        self, client, session, couple, stockage_muet
    ):
        personne, _ = couple
        lcb = _document(client, personne.id, "rapport_lcb_ft")

        autres = client.get(
            f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        ).json()["autres"]

        assert lcb not in [a["document_id"] for a in autres]
        assert not [a for a in autres if a["type"] == "rapport_lcb_ft"]
