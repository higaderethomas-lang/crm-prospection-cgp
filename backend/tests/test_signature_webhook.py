"""Le rappel du prestataire de signature.

Le sens montant : « untel a signé » remonte sans geste du conseiller. Ces
tests disent trois choses, dans cet ordre d'importance :

1. **Il emprunte le même chemin que le conseiller.** Un signataire constaté
   par le webhook conclut le document exactement comme le clic du conseiller, ni
   plus tôt ni plus tard.
2. **Il ne pilote pas le cycle.** Un refus ou une expiration sont reçus,
   tracés, et ne défont rien : refuser un document est une décision du
   conseiller.
3. **Il refuse ce qu'il ne peut pas authentifier.** L'endpoint est public ;
   sans le refus, un POST anonyme suffirait à signer un document.
"""

import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.compte_signature import CompteSignature
from app.models.reglementaire import DocumentGenere, EnveloppeSignature
from app.services import chiffrement, cycle_signature, mentions_legales
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_cabinet,
    make_prospect_avec_opportunite,
    make_utilisateur,
)

SECRET = "secret-de-l-abonnement"
REFERENCE = "sr_demo_2026"
ECHEANCE = (aujourdhui_paris() + timedelta(days=7)).isoformat()
JETON = "jeton-du-cabinet-de-test"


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
    # Aucun PDF signé rapatrié par défaut : les tests du rapatriement
    # posent eux-mêmes leur prestataire et leur Storage.
    monkeypatch.setattr(
        "app.routers.reglementaire.stockage_documents.lire_pdf_signe",
        lambda document_id: None,
    )
    return pdfs


@pytest.fixture
def dossier(session: SessionSql) -> dict:
    personne, _ = make_prospect_avec_opportunite(
        session, etape="r1", nom="Lambert", prenom="Pascal"
    )
    return {"personne": personne}


def _document_finalise(client: TestClient, personne_id, type_document: str) -> str:
    cree = client.post(
        f"/api/v1/personnes/{personne_id}/documents-reglementaires",
        json={"type": type_document},
    )
    assert cree.status_code == 201, cree.text
    document_id = cree.json()["id"]
    client.patch(
        f"/api/v1/documents-reglementaires/{document_id}",
        json={"contenu_html": f"<p>{type_document}</p>"},
    )
    client.post(f"/api/v1/documents-reglementaires/{document_id}/finaliser")
    return document_id


@pytest.fixture(autouse=True)
def compte_du_cabinet(session: SessionSql, monkeypatch):
    """Le compte Yousign du cabinet de dev, avec le secret de l'abonnement.
    L'envoi reste manuel (aucune session Yousign : la référence est posée
    à la main par `_document_en_signature`), et le rapatriement ne parle à
    personne tant qu'un test ne branche pas son prestataire."""
    from tests.socle import ID_UTILISATEUR_DEV
    from app.models.organisation import Utilisateur

    cabinet = mentions_legales.cabinet_de(session, session.get(Utilisateur, ID_UTILISATEUR_DEV))
    maintenant = datetime.now(timezone.utc)
    compte = CompteSignature(
        cabinet_id=cabinet.id, email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
        webhook_id="wh_1", webhook_secret_chiffre=chiffrement.chiffrer(SECRET),
        jeton_webhook=JETON, consentement_le=maintenant, dernier_controle_le=maintenant,
    )
    session.add(compte)
    session.flush()
    monkeypatch.setattr("app.services.enveloppe_signature.service_signature_configure", lambda *_: None)
    monkeypatch.setattr("app.services.compte_signature.service_du_compte", lambda *_: None)
    return compte


def _document_en_signature(
    client: TestClient, session: SessionSql, dossier: dict, signataires: list[dict],
    sur_enveloppe: bool = True,
) -> dict:
    """Un document parti en signature, avec la référence du prestataire posée
    dessus : l'état exact dans lequel un rappel peut arriver."""
    document_id = _document_finalise(client, dossier["personne"].id, "der")
    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document_id}/signature/envoyer",
        json={"date_limite": ECHEANCE, "signataires": signataires},
    )
    assert envoye.status_code == 200, envoye.text
    if sur_enveloppe:
        # La référence vit sur l'ENVELOPPE : l'envoi
        # unitaire en a fait une, d'un document.
        [enveloppe] = session.execute(
            sa.select(EnveloppeSignature).where(
                EnveloppeSignature.personne_id == dossier["personne"].id,
                EnveloppeSignature.statut == "envoyee",
            )
        ).scalars().all()
        enveloppe.reference_signature_externe = REFERENCE
    else:
        # Un envoi D'AVANT l'enveloppe : la référence sur le document, que
        # le rappel retrouve en repli.
        document = session.get(DocumentGenere, uuid.UUID(document_id))
        document.reference_signature_externe = REFERENCE
    session.commit()
    return envoye.json()


def _signer_le_conseiller(client: TestClient, envoye: dict) -> None:
    """Le conseiller signe chaque document en premier ; ici il
    le CONSTATE lui-même, comme en séance, pour que le rappel du client
    puisse conclure."""
    conseiller = next(s for s in envoye["signataires"] if s["personne_id"] is None)
    r = client.post(
        f"/api/v1/signataires/{conseiller['id']}/signature",
        json={"date": aujourdhui_paris().isoformat()},
    )
    assert r.status_code == 200, r.text


def _evenement(nom: str, email: str | None = None, reference: str = REFERENCE) -> dict:
    corps: dict = {
        "event_id": str(uuid.uuid4()),
        "event_time": str(int(time.time())),
        "event_name": nom,
        "sandbox": True,
        "data": {"signature_request": {"id": reference, "status": "done"}},
    }
    if email is not None:
        corps["data"]["signer"] = {
            "id": "signer_1",
            "status": "signed",
            "info": {"first_name": "Pascal", "last_name": "Lambert", "email": email},
        }
    return corps


def _appeler(client: TestClient, corps: dict, secret: str | None = SECRET, jeton: str = JETON):
    brut = json.dumps(corps).encode()
    entetes = {"content-type": "application/json"}
    if secret is not None:
        entetes["x-yousign-signature-256"] = (
            "sha256="
            + hmac.new(secret.encode(), brut, hashlib.sha256).hexdigest()
        )
    return client.post(f"/api/v1/signature/webhook/{jeton}", content=brut, headers=entetes)


def test_un_signataire_qui_signe_remonte_seul(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """`signer.done` constate CE signataire, et lui seul : chez nous un
    document en porte plusieurs, c'est l'adresse qui les départage."""
    envoye = _document_en_signature(
        client,
        session,
        dossier,
        [
            {"nom": "Lambert Pascal", "email": "pascal@exemple.com"},
            {"nom": "Vasseur Géraldine", "email": "geraldine@exemple.com"},
        ],
    )
    document_id = envoye["id"]

    reponse = _appeler(client, _evenement("signer.done", "pascal@exemple.com"))
    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"recu": True, "connu": True, "applique": True}

    relu = client.get(f"/api/v1/documents-reglementaires/{document_id}").json()
    assert relu["nb_signes"] == 1
    # Le conseiller devant, puis les deux désignés.
    assert relu["nb_signataires"] == 3
    # Un sur trois : le document reste en signature.
    assert relu["statut"] == "envoye_signature"


def test_la_derniere_signature_recue_conclut_le_document(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Le point de passage est le même que celui du conseiller : la
    contre-signature conclut, qu'elle vienne d'un clic ou d'un rappel."""
    envoye = _document_en_signature(
        client,
        session,
        dossier,
        [
            {"nom": "Lambert Pascal", "email": "pascal@exemple.com"},
            {"nom": "Vasseur Géraldine", "email": "geraldine@exemple.com"},
        ],
    )
    _signer_le_conseiller(client, envoye)
    _appeler(client, _evenement("signer.done", "pascal@exemple.com"))
    _appeler(client, _evenement("signer.done", "geraldine@exemple.com"))

    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"
    assert relu["signe_le"] == aujourdhui_paris().isoformat()
    session.expire_all()


def test_la_demande_terminee_constate_le_reste(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Le filet : un `signer.done` perdu laisserait un document signé chez le
    prestataire et en attente chez nous. `signature_request.done` affirme que
    tout le monde a signé, comme la confirmation en bloc du conseiller."""
    envoye = _document_en_signature(
        client,
        session,
        dossier,
        [
            {"nom": "Lambert Pascal", "email": "pascal@exemple.com"},
            {"nom": "Vasseur Géraldine", "email": "geraldine@exemple.com"},
        ],
    )
    reponse = _appeler(client, _evenement("signature_request.done"))
    assert reponse.status_code == 200, reponse.text

    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["nb_signes"] == 3
    assert relu["statut"] == "signe"
    session.expire_all()
    # L'enveloppe se conclut derrière ses documents.
    assert session.execute(
        sa.select(EnveloppeSignature.statut).where(
            EnveloppeSignature.reference_signature_externe == REFERENCE
        )
    ).scalar_one() == "signee"


@pytest.mark.parametrize("nom", ["signature_request.done", "signer.done"])
def test_la_date_de_signature_est_celle_du_geste(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict, nom: str
) -> None:
    """Un rappel retenté deux jours plus tard date la signature du jour du
    geste (`event_time`, couvert par le HMAC), pas du jour de réception."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    _signer_le_conseiller(client, envoye)
    corps = _evenement(nom, "pascal@exemple.com" if nom == "signer.done" else None)
    il_y_a_deux_jours = datetime.now(timezone.utc) - timedelta(days=2)
    corps["event_time"] = str(int(il_y_a_deux_jours.timestamp()))
    assert _appeler(client, corps).json()["applique"] is True
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    attendu = aujourdhui_paris(il_y_a_deux_jours)
    assert relu["statut"] == "signe"
    session.expire_all()
    client_ligne = next(
        s for s in cycle_signature.signataires_de(session, uuid.UUID(envoye["id"]))
        if s.email == "pascal@exemple.com"
    )
    assert client_ligne.signe_le == attendu


def test_un_event_time_dans_le_futur_est_borne_a_aujourd_hui(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    corps = _evenement("signature_request.done")
    corps["event_time"] = str(int(time.time()) + 3 * 24 * 3600)
    assert _appeler(client, corps).json()["applique"] is True
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["signe_le"] == aujourdhui_paris().isoformat()


def test_un_rappel_reemis_ne_change_rien_et_ne_leve_pas(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Le prestataire réessaie tant qu'il n'a pas son 2xx : le même événement
    arrive deux fois. Sans idempotence, le second passage lèverait
    `deja_signe` (409) et le prestataire réessaierait encore."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    _signer_le_conseiller(client, envoye)
    premier = _appeler(client, _evenement("signer.done", "pascal@exemple.com"))
    second = _appeler(client, _evenement("signer.done", "pascal@exemple.com"))

    assert premier.json()["applique"] is True
    assert second.status_code == 200
    assert second.json()["applique"] is False
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["nb_signes"] == 2
    session.expire_all()


def test_une_adresse_inconnue_du_document_ne_signe_pour_personne(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    reponse = _appeler(client, _evenement("signer.done", "inconnu@exemple.com"))
    assert reponse.status_code == 200
    assert reponse.json()["applique"] is False
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["nb_signes"] == 0


def test_le_refus_du_signataire_ne_defait_rien(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Un refus renvoie le document à l'édition et rouvre la proposition :
    c'est une décision du conseiller, pas un statut recopié."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    for nom in ("signer.declined", "signature_request.expired"):
        reponse = _appeler(client, _evenement(nom, "pascal@exemple.com"))
        assert reponse.status_code == 200
        assert reponse.json()["applique"] is False

    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"
    session.expire_all()


def _notifications_signature(session: SessionSql) -> list:
    from app.models.notification import Notification

    session.expire_all()
    return list(session.execute(
        sa.select(Notification).where(Notification.type == "signature_yousign")
    ).scalars())


def test_un_refus_previent_l_expediteur_une_seule_fois(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Un refus chez Yousign ne va pas qu'au journal. Il pose UNE notification à l'expéditeur, lien vers la fiche du
    client ; rejoué (autre `event_id`, ou l'événement de demande qui suit),
    il n'en pose pas une seconde. Aucun statut ne bouge."""
    from tests.socle import ID_UTILISATEUR_DEV

    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    assert _appeler(client, _evenement("signer.declined", "pascal@exemple.com")).status_code == 200
    [notification] = _notifications_signature(session)
    assert notification.utilisateur_id == ID_UTILISATEUR_DEV
    assert notification.lien == f"/prospect/{dossier['personne'].id}/fiche"
    assert "refusée" in notification.titre

    _appeler(client, _evenement("signer.declined", "pascal@exemple.com"))
    _appeler(client, _evenement("signature_request.declined"))
    assert len(_notifications_signature(session)) == 1
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"


def test_une_expiration_et_une_annulation_previennent_aussi(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    _appeler(client, _evenement("signature_request.expired"))
    _appeler(client, _evenement("signature_request.canceled"))
    titres = sorted(n.titre.split(" :")[0] for n in _notifications_signature(session))
    assert titres == ["Signature annulée", "Signature expirée"]


def test_une_reference_inconnue_est_ignoree_sans_erreur(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """L'abonnement peut porter sur tout un workspace : un rappel qui ne nous
    concerne pas n'est pas une panne."""
    reponse = _appeler(
        client, _evenement("signature_request.done", reference="sr_d_un_autre")
    )
    assert reponse.status_code == 200
    assert reponse.json() == {"recu": True, "connu": False}


def test_une_enveloppe_d_un_autre_cabinet_est_ignoree(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
) -> None:
    """Le jeton designe le compte du cabinet de dev. Une enveloppe envoyee
    par un conseiller d'un AUTRE cabinet, mais portant la meme reference (un
    rejeu, ou un hasard sur un identifiant Yousign), ne doit rien conclure :
    sinon le jeton public d'un cabinet suffirait a signer les enveloppes de
    n'importe quel autre."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    autre_cabinet = make_cabinet(session)
    autre_conseiller = make_utilisateur(session, cabinet=autre_cabinet)
    [enveloppe] = session.execute(
        sa.select(EnveloppeSignature).where(
            EnveloppeSignature.reference_signature_externe == REFERENCE
        )
    ).scalars().all()
    enveloppe.envoyee_par = autre_conseiller.id
    session.commit()

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"recu": True, "connu": False}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"
    assert relu["nb_signes"] == 0


def test_une_enveloppe_sans_expediteur_est_ignoree(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
) -> None:
    """Sans `envoyee_par` (ligne ancienne, ou effacee), aucun cabinet ne se
    resout : le rappel ne peut pas prouver qu'il vise le bon cabinet, il est
    ignore comme une demande inconnue."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    [enveloppe] = session.execute(
        sa.select(EnveloppeSignature).where(
            EnveloppeSignature.reference_signature_externe == REFERENCE
        )
    ).scalars().all()
    enveloppe.envoyee_par = None
    session.commit()

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"recu": True, "connu": False}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"


def test_le_corps_a_plat_est_accepte_aussi(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Le prestataire imbrique sous `data`. La racine est acceptée pour un
    rejeu manuel : ne lire que la racine ferait passer tous les événements
    en 200 sans rien changer."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    reponse = _appeler(
        client,
        {
            "event_id": str(uuid.uuid4()),
            "event_time": str(int(time.time())),
            "event_name": "signature_request.done",
            "signature_request": {"id": REFERENCE, "status": "done"},
        },
    )
    assert reponse.status_code == 200
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"


def test_un_hmac_faux_est_refuse(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    reponse = _appeler(
        client, _evenement("signature_request.done"), secret="pas-le-bon-secret"
    )
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "signature_webhook_invalide"
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"


def test_un_entete_non_ascii_est_refuse_sans_lever_500(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
) -> None:
    """`hmac.compare_digest` lève `TypeError` sur deux `str` dès que l'un
    porte un caractère hors ASCII : un en-tête forgé ne doit jamais pouvoir
    provoquer un 500."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    brut = json.dumps(_evenement("signature_request.done")).encode()
    reponse = client.post(
        f"/api/v1/signature/webhook/{JETON}",
        content=brut,
        headers={
            "content-type": "application/json",
            "x-yousign-signature-256": "sha256=é".encode("utf-8"),
        },
    )
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "signature_webhook_invalide"
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"


def test_un_hmac_juste_passe(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    reponse = _appeler(client, _evenement("signature_request.done"), secret=SECRET)
    assert reponse.status_code == 200, reponse.text
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"


def test_sans_signature_hmac_tout_est_refuse(client, session, dossier, stockage_muet):
    envoye = _document_en_signature(client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}])
    reponse = _appeler(client, _evenement("signature_request.done"), secret=None)
    assert reponse.status_code == 401
    assert reponse.json()["erreur"]["code"] == "signature_webhook_invalide"
    assert client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()["statut"] == "envoye_signature"


def test_un_jeton_inconnu_est_refuse(client, session, dossier, stockage_muet):
    reponse = _appeler(client, _evenement("signature_request.done"), jeton="pas-un-compte")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "webhook_inconnu"


def test_l_ancienne_route_globale_n_existe_plus(client):
    assert client.post("/api/v1/signature/webhook", json={}).status_code == 404


def test_un_corps_illisible_est_refuse(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    brut = b"ceci n'est pas du json"
    entete = "sha256=" + hmac.new(SECRET.encode(), brut, hashlib.sha256).hexdigest()
    reponse = client.post(
        f"/api/v1/signature/webhook/{JETON}",
        content=brut,
        headers={"content-type": "application/json", "x-yousign-signature-256": entete},
    )
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "corps_illisible"


def _envoyer_enveloppe_de_deux(client: TestClient, session: SessionSql, dossier: dict) -> dict:
    """La lettre de mission ET un DER dans la même enveloppe : c'est le cas
    que l'enveloppe existe pour servir."""
    personne_id = dossier["personne"].id
    rapport = _document_finalise(client, personne_id, "lettre_mission")
    der = _document_finalise(client, personne_id, "der")
    r = client.post(
        f"/api/v1/personnes/{personne_id}/enveloppes-signature",
        json={
            "nom": "Conformité client",
            "expire_le": ECHEANCE,
            "signataires": [{"personne_id": str(personne_id),
                             "nom": "Bruno GUILLOT", "email": "bruno@exemple.com"}],
            "documents": [{"document_id": rapport}, {"document_id": der}],
        },
    )
    assert r.status_code == 201, r.text
    enveloppe = session.get(EnveloppeSignature, uuid.UUID(r.json()["id"]))
    enveloppe.reference_signature_externe = REFERENCE
    session.commit()
    return {"enveloppe_id": r.json()["id"], "rapport": rapport, "der": der,
            "signataires": r.json()["documents"]}


def test_un_signer_done_constate_sur_chaque_document_de_l_enveloppe(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Chez le prestataire, un signataire signe tous ses documents d'un
    coup : l'événement vaut pour chacun où son adresse est attendue."""
    envoi = _envoyer_enveloppe_de_deux(client, session, dossier)
    reponse = _appeler(client, _evenement("signer.done", "bruno@exemple.com"))
    assert reponse.json() == {"recu": True, "connu": True, "applique": True}
    for document_id in (envoi["rapport"], envoi["der"]):
        relu = client.get(f"/api/v1/documents-reglementaires/{document_id}").json()
        assert relu["nb_signes"] == 1
        assert relu["statut"] == "envoye_signature"  # le conseiller manque


def test_la_demande_terminee_conclut_toute_l_enveloppe(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    envoi = _envoyer_enveloppe_de_deux(client, session, dossier)
    reponse = _appeler(client, _evenement("signature_request.done"))
    assert reponse.json()["applique"] is True
    for document_id in (envoi["rapport"], envoi["der"]):
        assert client.get(
            f"/api/v1/documents-reglementaires/{document_id}"
        ).json()["statut"] == "signe"
    session.expire_all()
    assert session.get(EnveloppeSignature, uuid.UUID(envoi["enveloppe_id"])).statut == "signee"
    # Réémis : plus rien n'attend, rien ne bouge, pas d'erreur.
    assert _appeler(client, _evenement("signature_request.done")).json()["applique"] is False


def test_une_enveloppe_annulee_ignore_le_rappel(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    envoi = _envoyer_enveloppe_de_deux(client, session, dossier)
    r = client.post(f"/api/v1/enveloppes-signature/{envoi['enveloppe_id']}/annuler")
    assert r.status_code == 200, r.text
    reponse = _appeler(client, _evenement("signature_request.done"))
    assert reponse.json() == {"recu": True, "connu": True, "applique": False}


def test_un_envoi_d_avant_l_enveloppe_remonte_encore(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Le repli : la référence sur le document seul, comme avant
    l'enveloppe. Rien de ce qui est parti ne devient sourd."""
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}], sur_enveloppe=False,
    )
    reponse = _appeler(client, _evenement("signer.done", "pascal@exemple.com"))
    assert reponse.json()["applique"] is True
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["nb_signes"] == 1


def test_un_document_seul_d_un_autre_cabinet_est_ignore(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
) -> None:
    """Le repli (document seul, sans enveloppe) suit la même garde que
    l'enveloppe : un document dont `genere_par` pointe un conseiller d'un
    AUTRE cabinet ne doit rien conclure sur le jeton du cabinet de dev."""
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}], sur_enveloppe=False,
    )
    autre_cabinet = make_cabinet(session)
    autre_conseiller = make_utilisateur(session, cabinet=autre_cabinet)
    document = session.get(DocumentGenere, uuid.UUID(envoye["id"]))
    document.genere_par = autre_conseiller.id
    session.commit()

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"recu": True, "connu": False}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "envoye_signature"
    assert relu["nb_signes"] == 0


def test_avec_un_compte_l_envoi_unitaire_ne_porte_aucun_signal(client, session, dossier, stockage_muet):
    envoye = _document_en_signature(client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}])
    assert envoye["signature_electronique"] is None


# --- Le rapatriement du PDF signé --------------------------------------------
# Une fois signé, le PDF signé remplace l'original : c'est la version la plus
# officielle. Le rappel qui CONCLUT télécharge la version signée chez le
# prestataire et l'écrit en Storage ({id}-signe.pdf) ; un échec se journalise
# et ne défait JAMAIS la conclusion.


class _PrestataireQuiRendLesPdfs:
    # `_session` : le rappel ferme la session Yousign après usage,
    # même sur un compte de test.
    _session = SimpleNamespace(fermer=lambda: None)

    def __init__(self, contenus=None, erreur: Exception | None = None) -> None:
        self.references: list[str] = []
        self._contenus = contenus
        self._erreur = erreur

    def telecharger_documents_signes(self, reference: str):
        self.references.append(reference)
        if self._erreur is not None:
            raise self._erreur
        return self._contenus


def _brancher_rapatriement(monkeypatch, prestataire) -> dict:
    signes: dict[uuid.UUID, bytes] = {}
    monkeypatch.setattr(
        "app.services.compte_signature.service_du_compte", lambda *_: prestataire
    )
    monkeypatch.setattr(
        "app.services.stockage_documents.enregistrer_pdf_signe",
        lambda document_id, contenu: signes.__setitem__(document_id, contenu),
    )
    return signes


def test_le_rappel_complet_rapatrie_le_pdf_signe(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    prestataire = _PrestataireQuiRendLesPdfs([b"%PDF-signe"])
    signes = _brancher_rapatriement(monkeypatch, prestataire)
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}],
    )

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["applique"] is True
    assert prestataire.references == [REFERENCE]
    assert signes == {uuid.UUID(envoye["id"]): b"%PDF-signe"}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"


def test_la_derniere_signature_recue_rapatrie_aussi(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    """Le chemin fin (`signer.done` du dernier signataire) conclut lui aussi :
    il rapatrie donc lui aussi. Et pas avant : une signature sur deux ne
    demande rien au prestataire, le document n'est pas encore signé chez lui."""
    prestataire = _PrestataireQuiRendLesPdfs([b"%PDF-signe"])
    signes = _brancher_rapatriement(monkeypatch, prestataire)
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}],
    )
    _signer_le_conseiller(client, envoye)
    assert prestataire.references == []

    _appeler(client, _evenement("signer.done", "pascal@exemple.com"))

    assert prestataire.references == [REFERENCE]
    assert signes == {uuid.UUID(envoye["id"]): b"%PDF-signe"}


def test_un_echec_du_telechargement_ne_defait_pas_la_conclusion(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    """BEST-EFFORT : le statut passe `signe` quoi qu'il
    arrive chez le prestataire - il garde les originaux, rien n'est perdu."""
    prestataire = _PrestataireQuiRendLesPdfs(erreur=RuntimeError("panne"))
    signes = _brancher_rapatriement(monkeypatch, prestataire)
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}],
    )

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["applique"] is True
    assert signes == {}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"
    session.expire_all()


def test_une_panne_storage_ne_defait_pas_la_conclusion(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    """L'autre moitié du best-effort : le prestataire répond, c'est Storage
    qui tombe (503 `stockage_indisponible`). Même promesse."""
    prestataire = _PrestataireQuiRendLesPdfs([b"%PDF-signe"])
    monkeypatch.setattr(
        "app.services.compte_signature.service_du_compte", lambda *_: prestataire
    )

    def storage_en_panne(document_id, contenu):
        from app.erreurs import ErreurApi

        raise ErreurApi("stockage_indisponible", "Storage en panne.", 503)

    monkeypatch.setattr(
        "app.services.stockage_documents.enregistrer_pdf_signe",
        storage_en_panne,
    )
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}],
    )

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"


def test_un_compte_de_pdf_qui_ne_colle_pas_n_ecrit_rien(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict,
    monkeypatch,
) -> None:
    """Deux PDF pour un document : apparier au rang écrirait le PDF d'un
    document sous la clé d'un autre. On n'écrit rien, on journalise."""
    prestataire = _PrestataireQuiRendLesPdfs([b"%PDF-a", b"%PDF-b"])
    signes = _brancher_rapatriement(monkeypatch, prestataire)
    envoye = _document_en_signature(
        client, session, dossier,
        [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}],
    )

    reponse = _appeler(client, _evenement("signature_request.done"))

    assert reponse.status_code == 200, reponse.text
    assert signes == {}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"


def test_un_corps_rejoue_est_ignore_sans_effet(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Un corps capturé, HMAC compris, ne se rejoue pas
    indéfiniment. Le même `event_id` ne produit plus rien la seconde fois."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    _signer_le_conseiller(client, envoye)
    corps = _evenement("signer.done", "pascal@exemple.com")
    premier = _appeler(client, corps)
    second = _appeler(client, corps)
    assert premier.json()["applique"] is True
    assert second.status_code == 200
    assert second.json() == {"recu": True, "ignore": "doublon"}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["nb_signes"] == 2


def test_un_evenement_sans_effet_est_note_aussi(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    corps = _evenement("signature_request.done", reference="demande-inconnue")
    assert _appeler(client, corps).json() == {"recu": True, "connu": False}
    assert _appeler(client, corps).json() == {"recu": True, "ignore": "doublon"}


def test_un_evenement_de_plus_de_cinq_jours_est_ignore(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    corps = _evenement("signature_request.done")
    corps["event_time"] = str(int(time.time()) - 5 * 24 * 3600 - 60)
    assert _appeler(client, corps).json() == {"recu": True, "ignore": "trop_ancien"}
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] != "signe"


def test_une_retentative_de_quatre_jours_passe(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Yousign retente jusqu'à environ 4 jours avec le même `event_time`."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    corps = _evenement("signature_request.done")
    corps["event_time"] = str(int(time.time()) - 4 * 24 * 3600)
    assert _appeler(client, corps).json()["applique"] is True
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"


@pytest.mark.parametrize("cle", ["event_id", "event_time"])
def test_sans_identifiant_ou_date_le_corps_est_illisible(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict, cle: str
) -> None:
    corps = _evenement("signature_request.done")
    del corps[cle]
    reponse = _appeler(client, corps)
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "corps_illisible"


def test_un_meme_event_id_sur_deux_comptes_agit_sur_chacun(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """Deux cabinets peuvent partager un espace Yousign : le même événement
    arrive sur les deux URL. Le rappel reçu par le mauvais cabinet ne doit
    pas brûler l'`event_id` du bon (clé `(compte_id, event_id)`)."""
    envoye = _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )
    maintenant = datetime.now(timezone.utc)
    session.add(
        CompteSignature(
            cabinet_id=make_cabinet(session).id,
            email_chiffre=chiffrement.chiffrer("t@autre.test"),
            mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1",
            workspace_nom="Siège", webhook_id="wh_2",
            webhook_secret_chiffre=chiffrement.chiffrer("secret-de-l-autre"),
            jeton_webhook="jeton-de-l-autre-cabinet", consentement_le=maintenant,
            dernier_controle_le=maintenant,
        )
    )
    session.commit()
    corps = _evenement("signature_request.done")

    autre = _appeler(client, corps, secret="secret-de-l-autre", jeton="jeton-de-l-autre-cabinet")
    bon = _appeler(client, corps)

    assert autre.json() == {"recu": True, "connu": False}
    assert bon.json()["applique"] is True
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"
    assert _appeler(client, corps).json() == {"recu": True, "ignore": "doublon"}
    assert _appeler(
        client, corps, secret="secret-de-l-autre", jeton="jeton-de-l-autre-cabinet"
    ).json() == {"recu": True, "ignore": "doublon"}


def test_un_event_time_infini_est_illisible(
    client: TestClient, session: SessionSql, dossier: dict, stockage_muet: dict
) -> None:
    """`json.loads` accepte `Infinity` ; `int()` lèverait `OverflowError`
    (500) sans garde."""
    brut = (
        b'{"event_id": "evt-infini", "event_time": Infinity, '
        b'"event_name": "signature_request.done"}'
    )
    entete = "sha256=" + hmac.new(SECRET.encode(), brut, hashlib.sha256).hexdigest()
    reponse = client.post(
        f"/api/v1/signature/webhook/{JETON}",
        content=brut,
        headers={"content-type": "application/json", "x-yousign-signature-256": entete},
    )
    assert reponse.status_code == 400
    assert reponse.json()["erreur"]["code"] == "corps_illisible"
