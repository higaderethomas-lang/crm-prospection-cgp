"""Le cycle de signature des documents de la conformité client :
signataires, échéance et retard, prestataire branché ou non, relance,
constatation à la main.

L'invariant que ce module garde : un document n'est `signe` que quand tous les
signataires attendus ont signé.
"""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.main import app
from app.models.emails import CompteGoogle
from app.models.reglementaire import DocumentGenere
from app.routers.mails import obtenir_envoyeur
from app.services.chiffrement import chiffrer
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_prospect_avec_opportunite,
)


@pytest.fixture
def stockage_muet(monkeypatch) -> dict:
    """Storage en mémoire : ces tests exercent le cycle, pas le stockage (le
    contrat du stockage a son propre module de test)."""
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
def dossier(session: SessionSql) -> dict:
    """Un prospect à la découverte, la fiche du cabinet complète (`client`) :
    de quoi générer son DER et le faire signer."""
    personne, opportunite = make_prospect_avec_opportunite(
        session, etape="r1", nom="Guillot", prenom="Bruno"
    )
    return {"personne": personne, "opportunite": opportunite}


def _dev(session: SessionSql):
    from app.models.organisation import Utilisateur
    from tests.socle import ID_UTILISATEUR_DEV

    return session.get(Utilisateur, ID_UTILISATEUR_DEV)


def _conseiller(session: SessionSql) -> str:
    """LE CONSEILLER SIGNE CHAQUE DOCUMENT, EN PREMIER (enveloppe) : il est le signataire 0 de tout envoi, désigné ou non."""
    dev = _dev(session)
    # « Prénom NOM », comme partout ailleurs.
    return f"{dev.prenom} {dev.nom.upper()}".strip()


def _signer_tout(client: TestClient, envoye: dict, jour: str) -> None:
    for signataire in envoye["signataires"]:
        r = client.post(f"/api/v1/signataires/{signataire['id']}/signature", json={"date": jour})
        assert r.status_code == 200, r.text


# Dates relatives au jour métier : une signature n'est jamais datée du futur
# (garde serveur), une échéance de signature l'est toujours.
def aujourdhui() -> str:
    """Lu au jour métier du TEST, jamais à l'import : une
    constante de module se figeait à la collecte, et un run qui traversait
    minuit signait « hier » un document généré aujourd'hui."""
    return aujourdhui_paris().isoformat()


def echeance() -> str:
    return (aujourdhui_paris() + timedelta(days=7)).isoformat()


def _lancer(client: TestClient, dossier: dict) -> dict:
    """Un DER brouillon du dossier, prêt à partir en signature."""
    reponse = client.post(
        f"/api/v1/personnes/{dossier['personne'].id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 201, reponse.text
    return {"document": reponse.json()}


def _mettre_en_signature(
    client: TestClient, document_id: str, signataires: list[dict]
) -> dict:
    client.patch(
        f"/api/v1/documents-reglementaires/{document_id}",
        json={"contenu_html": "<p>Document d'entrée en relation.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{document_id}/finaliser")
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{document_id}/signature/envoyer",
        json={"date_limite": echeance(), "signataires": signataires},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_sans_signataire_designe_le_client_est_le_signataire(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """L'envoi garde son corps optionnel : les appels d'avant le
    cycle continuent de marcher, avec le client pour unique signataire."""
    lance = _lancer(client, dossier)
    document_id = lance["document"]["id"]
    client.patch(
        f"/api/v1/documents-reglementaires/{document_id}",
        json={"contenu_html": "<p>Rapport.</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{document_id}/finaliser")
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{document_id}/signature/envoyer"
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    # Le conseiller devant, le client derrière : deux signataires.
    assert corps["nb_signataires"] == 2
    assert corps["signataires"][0]["nom"] == _conseiller(session)
    assert corps["signataires"][1]["personne_id"] == str(dossier["personne"].id)
    assert corps["date_limite_signature"] is None
    assert corps["en_retard"] is False


def test_le_serveur_dit_qu_un_document_est_en_retard(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """« Il faut que tu le relances, on a passé la date. » La règle est
    serveur : deux onglets sur deux versions du front en donneraient sinon
    deux lectures."""
    lance = _lancer(client, dossier)
    document_id = lance["document"]["id"]
    _mettre_en_signature(client, document_id, [{"nom": "Vasseur Pierre"}])

    document = session.get(DocumentGenere, uuid.UUID(document_id))
    document.date_limite_signature = aujourdhui_paris() - timedelta(days=1)
    session.flush()

    corps = client.get(
        f"/api/v1/documents-reglementaires/{document_id}"
    ).json()
    assert corps["en_retard"] is True
    assert corps["nb_signes"] == 0


def test_aucun_prestataire_branche_aucune_reference_externe(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Le mode « signature constatée » tourne sans prestataire : l'adaptateur
    ne rend aucune référence, et rien ne bloque pour autant."""
    lance = _lancer(client, dossier)
    document_id = lance["document"]["id"]
    _mettre_en_signature(client, document_id, [{"nom": "Vasseur Pierre"}])
    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(document_id))
    assert document.reference_signature_externe is None
    assert document.statut == "envoye_signature"


def test_le_prestataire_branche_pose_sa_reference_et_le_titre(
    client: TestClient,
    session: SessionSql,
    dossier: dict,
    stockage_muet: dict,
    monkeypatch,
) -> None:
    """Avec un prestataire, la référence de sa demande est stockée : c'est par
    elle que son rappel retrouvera le document. Et le signataire lit
    le LIBELLÉ du document dans son e-mail, jamais la valeur d'enum ; le nom
    qui l'envoie est celui du CABINET du conseiller, jamais le nôtre."""

    vus: dict = {}

    class Prestataire:
        _session = SimpleNamespace(fermer=lambda: None)

        def envoyer(self, demande):
            vus["signataires"] = list(demande.signataires)
            vus["titre"] = demande.documents[0].titre
            vus["expediteur"] = demande.expediteur
            return "sr_2026"

    monkeypatch.setattr(
        "app.services.enveloppe_signature.service_signature_configure",
        lambda *_: Prestataire(),
    )

    lance = _lancer(client, dossier)
    document_id = lance["document"]["id"]
    _mettre_en_signature(
        client, document_id, [{"nom": "Vasseur Pierre", "email": "p@vasseur.test"}]
    )
    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(document_id))
    # La référence vit sur l'ENVELOPPE, le document n'en
    # porte plus : c'est elle que le rappel du prestataire retrouve.
    from app.models.reglementaire import EnveloppeSignature
    [enveloppe] = session.execute(
        sa.select(EnveloppeSignature).where(
            EnveloppeSignature.personne_id == dossier["personne"].id
        )
    ).scalars().all()
    assert enveloppe.reference_signature_externe == "sr_2026"
    assert document.reference_signature_externe is None
    assert document.statut == "envoye_signature"
    # Le conseiller devant, le client désigné derrière.
    assert vus["signataires"][0][0] == _conseiller(session)
    assert vus["signataires"][-1] == ("Vasseur Pierre", "p@vasseur.test")
    assert vus["titre"] == "Document d'entrée en relation (DER)"


def test_un_prestataire_en_panne_laisse_le_document_en_signature(
    client: TestClient,
    session: SessionSql,
    dossier: dict,
    stockage_muet: dict,
    monkeypatch,
) -> None:
    """La promesse : le cycle tournait sans prestataire, il ne se met
    pas à dépendre du sien. Une panne rend `None`, la transition reste acquise
    et le conseiller constate à la main."""

    class EnPanne:
        _session = SimpleNamespace(fermer=lambda: None)

        def envoyer(self, demande):
            return None

    monkeypatch.setattr(
        "app.services.enveloppe_signature.service_signature_configure",
        lambda *_: EnPanne(),
    )

    lance = _lancer(client, dossier)
    document_id = lance["document"]["id"]
    _mettre_en_signature(client, document_id, [{"nom": "Vasseur Pierre"}])
    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(document_id))
    assert document.statut == "envoye_signature"
    assert document.reference_signature_externe is None


def test_sans_compte_l_envoi_unitaire_part_en_repli_et_le_dit(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Sans compte Yousign, l'envoi n'est
    pas refusé, il part en signature constatée, et la réponse le dit pour
    que l'écran invite à brancher Yousign dans Réglages."""
    from app.services import enveloppe_signature

    lance = _lancer(client, dossier)
    envoye = _mettre_en_signature(
        client, lance["document"]["id"], [{"nom": "Vasseur Pierre", "email": "p@vasseur.test"}]
    )
    assert envoye["statut"] == "envoye_signature"
    assert envoye["signature_electronique"] == enveloppe_signature.SIGNAL_NON_CONFIGURE


def test_un_compte_a_reconnecter_l_envoi_unitaire_part_en_repli_avec_son_signal(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    """Un compte `a_reconnecter` ne doit plus être utilisé pour émettre :
    l'envoi unitaire part en repli comme sans compte, SANS
    tenter de connexion, et la réponse porte le signal `a_reconnecter`
    (distinct de `non_configure` : le titulaire A un compte, cassé)."""
    from datetime import datetime, timezone

    from app.models.compte_signature import CompteSignature
    from app.services import chiffrement, enveloppe_signature, mentions_legales, signature_yousign

    def _interdit(*_a, **_kw):
        raise AssertionError("aucune connexion Yousign attendue pour un compte a_reconnecter")

    monkeypatch.setattr(signature_yousign, "ouvrir_session", _interdit)
    cabinet = mentions_legales.cabinet_de(session, _dev(session))
    maintenant = datetime.now(timezone.utc)
    session.add(CompteSignature(
        cabinet_id=cabinet.id, email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
        jeton_webhook="j", consentement_le=maintenant, dernier_controle_le=maintenant,
        etat="a_reconnecter",
    ))
    session.flush()

    lance = _lancer(client, dossier)
    envoye = _mettre_en_signature(
        client, lance["document"]["id"], [{"nom": "Vasseur Pierre", "email": "p@vasseur.test"}]
    )
    assert envoye["statut"] == "envoye_signature"
    assert envoye["signature_electronique"] == enveloppe_signature.SIGNAL_A_RECONNECTER


class EnvoyeurEspion:
    """Envoyeur injecté : capture l'appel au lieu de parler à Google."""

    def __init__(self, resultat: bool = True) -> None:
        self.resultat = resultat
        self.appels: list[tuple] = []

    def envoyer(self, expediteur_id, destinataire, sujet, corps) -> bool:
        self.appels.append((expediteur_id, destinataire, sujet, corps))
        return self.resultat


@pytest.fixture
def boite_connectee(session: SessionSql, monkeypatch):
    """Installation Google configurée et boîte du CGP branchée : les deux
    préalables de tout envoi immédiat."""
    monkeypatch.setattr(reglages, "google_client_id", "id-client")
    monkeypatch.setattr(reglages, "google_client_secret", "secret-client")
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", Fernet.generate_key().decode())
    session.add(
        CompteGoogle(
            utilisateur_id=_dev(session).id,
            refresh_token=chiffrer("rt"),
            adresse="cgp@exemple.fr",
            connecte_le=datetime.now(timezone.utc),
        )
    )
    session.flush()


@pytest.fixture
def envoyeur() -> EnvoyeurEspion:
    espion = EnvoyeurEspion()
    app.dependency_overrides[obtenir_envoyeur] = lambda: espion
    return espion


def test_l_ordre_des_signataires_est_celui_de_la_saisie(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Deux signataires posés dans la même transaction partagent le même
    `created_at` : sans rang explicite, l'ordre de l'écran devient celui de
    leurs UUID et la liste danse d'un rendu à l'autre. Même piège que
    l'ordre des documents, déjà payé une fois."""
    lance = _lancer(client, dossier)
    document_id = lance["document"]["id"]
    attendus = ["Vasseur Géraldine", "Vasseur Pierre", "Guillot Bruno"]
    envoye = _mettre_en_signature(
        client, document_id, [{"nom": nom} for nom in attendus]
    )
    # Le conseiller devant (enveloppe), puis l'ordre de saisie.
    assert [s["nom"] for s in envoye["signataires"]] == [_conseiller(session)] + attendus
    relu = client.get(f"/api/v1/documents-reglementaires/{document_id}").json()
    assert [s["nom"] for s in relu["signataires"]] == [_conseiller(session)] + attendus


def test_sans_cabinet_le_client_lit_un_expediteur_neutre(
    client: TestClient,
    session: SessionSql,
    dossier: dict,
    stockage_muet: dict,
    monkeypatch,
) -> None:
    """Un conseiller rattaché à aucun cabinet envoie quand même, et son client
    ne lit jamais le nom de l'application : le prestataire signerait sinon le
    message d'un nom que le client d'un CGP n'a jamais entendu."""
    from app.services import mentions_legales

    vus: dict = {}

    class Prestataire:
        _session = SimpleNamespace(fermer=lambda: None)

        def envoyer(self, demande):
            vus["expediteur"] = demande.expediteur
            return "sr_sans_cabinet"

    monkeypatch.setattr(
        "app.services.enveloppe_signature.service_signature_configure",
        lambda *_: Prestataire(),
    )
    monkeypatch.setattr(
        mentions_legales, "cabinet_de", lambda session, utilisateur: None
    )

    lance = _lancer(client, dossier)
    _mettre_en_signature(
        client, lance["document"]["id"], [{"nom": "Vasseur Pierre", "email": "p@w.test"}]
    )
    assert vus["expediteur"] == "Votre conseiller"


def test_la_confirmation_manuelle_ne_parle_jamais_au_prestataire(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    """Le rapatriement du PDF signé est l'affaire du RAPPEL du
    prestataire. Un dossier signé à la main (papier, enveloppe sans
    référence externe) n'a rien à récupérer : aucun appel, aucune écriture
    `-signe.pdf`, et la conclusion reste exactement la même."""

    def bombe(*args, **kwargs):  # pragma: no cover
        raise AssertionError("aucun appel prestataire attendu sur le chemin manuel")

    monkeypatch.setattr(
        "app.services.signature_yousign.ServiceYousign.telecharger_documents_signes",
        bombe,
    )
    monkeypatch.setattr(
        "app.services.stockage_documents.enregistrer_pdf_signe", bombe
    )

    lance = _lancer(client, dossier)
    envoye = _mettre_en_signature(
        client,
        lance["document"]["id"],
        [{"nom": "Vasseur Géraldine", "email": "geraldine@exemple.com"}],
    )
    _signer_tout(client, envoye, aujourdhui())

    relu = client.get(
        f"/api/v1/documents-reglementaires/{lance['document']['id']}"
    ).json()
    assert relu["statut"] == "signe"
