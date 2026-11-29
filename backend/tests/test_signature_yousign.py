"""L'adaptateur Yousign en mode session.

Aucun appel réseau : `tests/faux_yousign.py` joue Yousign. Ce qui compte :
l'ordre des signataires (le conseiller d'abord), un champ par (document x
signataire qui le signe), la pièce jointe marquée annexe, et un refus qui
ne casse jamais l'envoi (rend `None`, retire le brouillon, et signale un
compte à reconnecter quand c'est la session qui est refusée)."""

import io
import uuid
import zipfile

import httpx
import pytest

from app.erreurs import ErreurApi
from app.services import stockage_documents
from app.services.signature_electronique import (
    DemandeSignature,
    DocumentASigner,
    titre_du_document,
)
from app.services.signature_yousign import EVENEMENTS_WEBHOOK, ServiceYousign
from app.services.yousign_session import ErreurSignature
from tests.faux_yousign import FauxYousign, pdf_de

DOC_1 = uuid.UUID("11111111-1111-1111-1111-111111111111")
DOC_2 = uuid.UUID("22222222-2222-2222-2222-222222222222")
CONSEILLER = ("Claude MERCIER", "claude@mercier.test")
CLIENT = ("Henri BERTIN", "henri@bertin.test")
CLIENTE = ("Géraldine VASSEUR", "geraldine@vasseur.test")


@pytest.fixture(autouse=True)
def pdfs(monkeypatch):
    contenus = {DOC_1: pdf_de(3), DOC_2: pdf_de(2)}
    monkeypatch.setattr(stockage_documents, "lire_pdf", lambda i: contenus.get(i))
    monkeypatch.setattr("app.services.yousign_session.time.sleep", lambda _s: None)
    return contenus


def _demande(signataires=(CONSEILLER, CLIENT), documents=None, pieces_jointes=()) -> DemandeSignature:
    emails = tuple(e.lower() for _, e in signataires if e)
    return DemandeSignature(
        nom="Entrée en relation",
        signataires=tuple(signataires),
        documents=tuple(documents) if documents is not None
        else (DocumentASigner(DOC_1, titre_du_document("der"), emails),),
        pieces_jointes=tuple(pieces_jointes),
    )


def _reponses_envoi() -> dict:
    docs, acteurs = iter(range(1, 50)), iter(range(1, 50))
    r = {
        "POST /signature_requests": lambda _r: httpx.Response(201, json={"id": "sr_1"}),
        "POST /signature_requests/sr_1/documents": lambda _r: httpx.Response(201, json={"id": f"doc_{next(docs)}"}),
        "PUT /signature_requests/sr_1/name": lambda _r: httpx.Response(200, json={}),
        "POST /draft/sr_1/actors": lambda _r: httpx.Response(201, json={"id": f"act_{next(acteurs)}"}),
        "PUT /draft/sr_1/actors/allow_custom_recipients_flow": lambda _r: httpx.Response(204),
        "POST /signature_requests/sr_1/send": lambda _r: httpx.Response(201, json={}),
        "DELETE /signature_requests/sr_1": lambda _r: httpx.Response(204),
    }
    for i in range(1, 10):
        r[f"POST /draft/sr_1/signers/act_{i}/fields"] = lambda _r: httpx.Response(201, json={})
        r[f"PUT /draft/sr_1/actors/act_{i}/move"] = lambda _r: httpx.Response(204)
        r[f"POST /signature_requests/sr_1/documents/doc_{i}/set_attachment_mark"] = (
            lambda _r: httpx.Response(200, json={"isAttachment": True})
        )
    return r


def _service(faux: FauxYousign, refus: list | None = None) -> ServiceYousign:
    return ServiceYousign(faux.session(), "ws_1", au_refus=(refus.append if refus is not None else None))


# --- l'envoi ------------------------------------------------------------


def test_une_demande_part_et_rend_sa_reference():
    faux = FauxYousign(reponses=_reponses_envoi())
    assert _service(faux).envoyer(_demande(signataires=(CONSEILLER,))) == "sr_1"
    assert faux.corps_de("POST", "/signature_requests") == [{"timezone": "Europe/Paris", "workspaceId": "ws_1"}]
    assert faux.corps_de("PUT", "/signature_requests/sr_1/name") == [{"name": "Entrée en relation"}]
    assert faux.appels[-1] == ("POST", "/signature_requests/sr_1/send")
    # Un seul signataire : pas de circuit ordonné à poser.
    assert ("PUT", "/draft/sr_1/actors/allow_custom_recipients_flow") not in faux.appels


def test_le_conseiller_signe_d_abord_puis_chaque_client_dans_l_ordre():
    faux = FauxYousign(reponses=_reponses_envoi())
    _service(faux).envoyer(_demande(signataires=(CONSEILLER, CLIENT, CLIENTE)))
    acteurs = faux.corps_de("POST", "/draft/sr_1/actors")
    assert [a["email"] for a in acteurs] == [CONSEILLER[1], CLIENT[1], CLIENTE[1]]
    assert acteurs[0]["firstName"] == "Claude" and acteurs[0]["lastName"] == "MERCIER"
    assert faux.corps_de("PUT", "/draft/sr_1/actors/allow_custom_recipients_flow") == [
        {"draftType": "signature_request", "allowCustomRecipientsFlow": True}
    ]
    assert faux.corps_de("PUT", "/draft/sr_1/actors/act_2/move") == [
        {"draftType": "signature_request", "actorType": "signer", "positionFrom": 0, "positionTo": 1}
    ]
    assert faux.corps_de("PUT", "/draft/sr_1/actors/act_3/move") == [
        {"draftType": "signature_request", "actorType": "signer", "positionFrom": 0, "positionTo": 2}
    ]
    assert ("PUT", "/draft/sr_1/actors/act_1/move") not in faux.appels
    # L'ordre est posé AVANT l'envoi.
    assert faux.appels.index(("PUT", "/draft/sr_1/actors/act_3/move")) < faux.appels.index(
        ("POST", "/signature_requests/sr_1/send")
    )


def test_un_champ_par_document_ou_le_signataire_signe_sur_la_derniere_page():
    faux = FauxYousign(reponses=_reponses_envoi())
    documents = (
        DocumentASigner(DOC_1, "Document d'entrée en relation (DER)", (CONSEILLER[1], CLIENT[1])),
        DocumentASigner(DOC_2, "Bilan patrimonial", (CONSEILLER[1],)),
    )
    _service(faux).envoyer(_demande(documents=documents))
    conseiller = faux.corps_de("POST", "/draft/sr_1/signers/act_1/fields")
    client = faux.corps_de("POST", "/draft/sr_1/signers/act_2/fields")
    assert conseiller == [
        {"draftType": "signature_request", "actorIdentityType": "classic", "type": "signature",
         "x": 77, "y": 700, "width": 120, "height": 40, "page": 3, "documentId": "doc_1"},
        {"draftType": "signature_request", "actorIdentityType": "classic", "type": "signature",
         "x": 77, "y": 700, "width": 120, "height": 40, "page": 2, "documentId": "doc_2"},
    ]
    # Le client ne signe que le DER, et son champ est décalé sous celui du conseiller.
    assert client == [
        {"draftType": "signature_request", "actorIdentityType": "classic", "type": "signature",
         "x": 77, "y": 650, "width": 120, "height": 40, "page": 3, "documentId": "doc_1"},
    ]


def test_le_titre_est_pose_apres_le_depot_des_documents():
    faux = FauxYousign(reponses=_reponses_envoi())
    documents = (
        DocumentASigner(DOC_1, "Document d'entrée en relation (DER)", (CONSEILLER[1],)),
        DocumentASigner(DOC_2, "Bilan patrimonial", (CONSEILLER[1],)),
    )
    _service(faux).envoyer(_demande(documents=documents))
    depots = [
        i for i, (methode, chemin) in enumerate(faux.appels)
        if methode == "POST" and chemin == "/signature_requests/sr_1/documents"
    ]
    index_nom = faux.appels.index(("PUT", "/signature_requests/sr_1/name"))
    assert depots and index_nom > max(depots)


def test_la_piece_jointe_part_marquee_annexe():
    faux = FauxYousign(reponses=_reponses_envoi())
    _service(faux).envoyer(_demande(pieces_jointes=(("Annexe de frais.pdf", b"%PDF-annexe"),)))
    assert ("POST", "/signature_requests/sr_1/documents/doc_2/set_attachment_mark") in faux.appels


def test_une_piece_jointe_refusee_ne_retient_pas_la_demande():
    reponses = _reponses_envoi()
    reponses["POST /signature_requests/sr_1/documents/doc_2/set_attachment_mark"] = (
        lambda _r: httpx.Response(400, json={"message": "no"})
    )
    reponses["DELETE /signature_requests/sr_1/documents/doc_2"] = lambda _r: httpx.Response(204)
    faux = FauxYousign(reponses=reponses)
    service = _service(faux)
    assert service.envoyer(_demande(pieces_jointes=(("Annexe.pdf", b"%PDF-a"),))) == "sr_1"
    assert ("DELETE", "/signature_requests/sr_1/documents/doc_2") in faux.appels
    # Et le refus SE DIT à l'appelant : la pièce est nommée.
    assert service.pieces_refusees == ["Annexe.pdf"]


def test_un_refus_retire_le_brouillon_et_rend_none():
    reponses = _reponses_envoi()
    reponses["POST /signature_requests/sr_1/send"] = lambda _r: httpx.Response(400, json={"message": "no"})
    faux = FauxYousign(reponses=reponses)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert faux.appels[-1] == ("DELETE", "/signature_requests/sr_1")
    assert refus == []  # un refus d'opération n'est pas un compte à reconnecter


def test_une_session_refusee_signale_le_compte_a_reconnecter():
    faux = FauxYousign(connexion_ok=False)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert len(refus) == 1 and "mot de passe" in refus[0]


def test_une_panne_pendant_l_envoi_ne_signale_rien_et_ne_rouvre_pas_de_session():
    reponses = _reponses_envoi()
    reponses["POST /draft/sr_1/actors"] = lambda _r: httpx.Response(
        503, headers={"content-type": "text/html"}, text="<a href='/authentication/logout'>x</a>"
    )
    faux = FauxYousign(reponses=reponses)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert refus == [] and faux.connexions == 1


def test_un_au_refus_qui_leve_ne_casse_pas_l_envoi_et_le_brouillon_part_quand_meme():
    """`au_refus` écrira en base : une panne dedans ne doit jamais sortir
    d'`envoyer` (contrat « ne lève jamais »), et le brouillon se retire
    avant qu'on tente de signaler quoi que ce soit (demande déjà créée
    quand la session se perd, comme un mot de passe changé en cours de
    route)."""
    reponses = _reponses_envoi()
    reponses["POST /draft/sr_1/actors"] = lambda _r: httpx.Response(401, json={"message": "Unauthorized"})
    faux = FauxYousign(reponses=reponses)

    def au_refus_casse(_message: str) -> None:
        raise RuntimeError("panne d'écriture en base")

    assert ServiceYousign(faux.session(), "ws_1", au_refus=au_refus_casse).envoyer(_demande()) is None
    assert faux.appels[-1] == ("DELETE", "/signature_requests/sr_1")


def test_une_session_perdue_en_cours_de_route_supprime_le_brouillon_sans_signaler():
    """La session peut être coupée APRÈS la création de la demande (pas
    seulement à la connexion initiale) : le brouillon déjà ouvert doit
    quand même être retiré. La reconnexion a réussi (mot de passe accepté) :
    rien ne dit que les accès sont faux, le compte n'est pas signalé (seul
    un refus de l'écran mot de passe met le compte à reconnecter)."""
    reponses = _reponses_envoi()
    reponses["POST /draft/sr_1/actors"] = lambda _r: httpx.Response(401, json={"message": "Unauthorized"})
    faux = FauxYousign(reponses=reponses)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert faux.appels[-1] == ("DELETE", "/signature_requests/sr_1")
    assert refus == []


def test_sans_adresse_ou_sans_document_rien_ne_part():
    faux = FauxYousign(reponses=_reponses_envoi())
    assert _service(faux).envoyer(_demande(signataires=(("Henri BERTIN", None),))) is None
    assert _service(faux).envoyer(_demande(documents=())) is None
    assert faux.appels == []


def test_sans_pdf_rien_ne_part(monkeypatch):
    monkeypatch.setattr(stockage_documents, "lire_pdf", lambda _i: None)
    faux = FauxYousign(reponses=_reponses_envoi())
    assert _service(faux).envoyer(_demande()) is None
    assert faux.appels == []


def test_une_panne_de_stockage_ne_casse_pas_l_envoi(monkeypatch):
    def panne(_i):
        raise ErreurApi("stockage_indisponible", "Stockage indisponible.", 503)

    monkeypatch.setattr(stockage_documents, "lire_pdf", panne)
    faux = FauxYousign(reponses=_reponses_envoi())
    assert _service(faux).envoyer(_demande()) is None


def test_yousign_injoignable_au_dernier_envoi_ne_supprime_pas_le_brouillon():
    """La demande a pu partir chez Yousign malgré la panne réseau constatée
    AU RETOUR du `send` : supprimer le brouillon romprait alors une
    enveloppe déjà envoyée. C'est le seul appel où la panne laisse le
    brouillon en place."""
    def injoignable(_r):
        raise httpx.ConnectError("panne réseau")

    reponses = _reponses_envoi()
    reponses["POST /signature_requests/sr_1/send"] = injoignable
    faux = FauxYousign(reponses=reponses)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert ("DELETE", "/signature_requests/sr_1") not in faux.appels
    assert refus == []


def test_une_panne_reseau_pendant_la_preparation_ne_signale_pas_le_compte():
    """Une panne réseau AVANT le `send` (ici : dépôt d'un document) n'est
    pas une session refusée : le brouillon part, mais le compte ne passe
    pas « à reconnecter »."""
    def injoignable(_r):
        raise httpx.ConnectError("panne réseau")

    reponses = _reponses_envoi()
    reponses["POST /signature_requests/sr_1/documents"] = injoignable
    faux = FauxYousign(reponses=reponses)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert faux.appels[-1] == ("DELETE", "/signature_requests/sr_1")
    assert refus == []


def test_un_429_persistant_pendant_l_envoi_ne_signale_pas_le_compte():
    """Yousign qui limite le rythme (429, même après les reprises internes)
    n'est pas non plus une session refusée."""
    reponses = _reponses_envoi()
    reponses["POST /draft/sr_1/actors"] = lambda _r: httpx.Response(429, json={"message": "Too Many Requests"})
    faux = FauxYousign(reponses=reponses)
    refus: list = []
    assert _service(faux, refus).envoyer(_demande()) is None
    assert faux.appels[-1] == ("DELETE", "/signature_requests/sr_1")
    assert refus == []


# --- annuler, télécharger ----------------------------------------------


def test_annuler_envoie_le_motif_attendu_et_ne_leve_jamais():
    faux = FauxYousign(reponses={"POST /signature_requests/sr_1/cancel": lambda _r: httpx.Response(500)})
    _service(faux).annuler("sr_1")  # ne lève pas
    assert faux.corps_de("POST", "/signature_requests/sr_1/cancel") == [{"reason": "contractualization_aborted"}]


def _listing(*noms, annexes=()):
    data = [{"id": f"d{i}", "name": n, "isAttachment": False} for i, n in enumerate(noms)]
    data += [{"id": f"a{i}", "name": n, "isAttachment": True} for i, n in enumerate(annexes)]
    return lambda _r: httpx.Response(200, json={"data": data})


def test_un_document_signe_revient_seul():
    faux = FauxYousign(reponses={
        "GET /signature_requests/sr_1/documents": _listing("DER.pdf"),
        "GET /signature_requests/sr_1/documents/download": lambda _r: httpx.Response(
            200, content=b"%PDF-signe", headers={"content-type": "application/pdf"}
        ),
    })
    assert _service(faux).telecharger_documents_signes("sr_1") == [b"%PDF-signe"]


def test_le_paquet_revient_dans_l_ordre_du_depot_sans_l_annexe():
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as archive:
        archive.writestr("Bilan.pdf", b"%PDF-bilan")
        archive.writestr("DER.pdf", b"%PDF-der")
        archive.writestr("Annexe.pdf", b"%PDF-annexe")
    faux = FauxYousign(reponses={
        "GET /signature_requests/sr_1/documents": _listing("DER.pdf", "Bilan.pdf", annexes=("Annexe.pdf",)),
        "GET /signature_requests/sr_1/documents/download": lambda _r: httpx.Response(
            200, content=tampon.getvalue(), headers={"content-type": "application/zip"}
        ),
    })
    assert _service(faux).telecharger_documents_signes("sr_1") == [b"%PDF-der", b"%PDF-bilan"]


def test_un_echec_du_telechargement_rend_none():
    faux = FauxYousign(reponses={"GET /signature_requests/sr_1/documents": lambda _r: httpx.Response(500)})
    assert _service(faux).telecharger_documents_signes("sr_1") is None


# --- l'onboarding --------------------------------------------------------


def test_lire_compte_rend_le_corps_de_me():
    faux = FauxYousign(me={"email": "titulaire@cabinet.test", "mfaFactors": []})
    assert _service(faux).lire_compte() == {"email": "titulaire@cabinet.test", "mfaFactors": []}


def test_les_espaces_du_compte():
    faux = FauxYousign(reponses={"GET /workspaces": lambda _r: httpx.Response(
        200, json={"data": [{"id": "ws_1", "name": "Siège"}, {"id": "ws_2", "name": "Agence"}]}
    )})
    assert _service(faux).lister_espaces() == [("ws_1", "Siège"), ("ws_2", "Agence")]


def test_le_quota_de_webhooks_lu_ou_inconnu():
    faux = FauxYousign(reponses={"GET /subscription": lambda _r: httpx.Response(
        200, json={"usage": {"remainingWebhooks": 7}}
    )})
    assert _service(faux).webhooks_restants() == 7
    faux.reponses["GET /subscription"] = lambda _r: httpx.Response(200, json={"current": {"type": "plus"}})
    assert _service(faux).webhooks_restants() is None


def test_creer_le_webhook_avec_le_corps_mesure_au_banc():
    faux = FauxYousign(reponses={"POST /webhooks": lambda _r: httpx.Response(201, json={"id": "wh_1", "secretKey": "k" * 32})})
    assert _service(faux).creer_webhook("https://crm.test/api/v1/signature/webhook/j", "ws_1") == ("wh_1", "k" * 32)
    assert faux.corps_de("POST", "/webhooks") == [{
        "endpoint": "https://crm.test/api/v1/signature/webhook/j",
        "description": "CRM Prospection : signature électronique",
        "subscribedEvents": list(EVENEMENTS_WEBHOOK),
        "scopes": ["*"],
        "autoRetry": True,
        "enabled": True,
        "workspaces": ["ws_1"],
        "sandbox": False,
    }]


def test_un_webhook_refuse_en_403_porte_son_code():
    faux = FauxYousign(reponses={"POST /webhooks": lambda _r: httpx.Response(403, json={"message": "Forbidden"})})
    with pytest.raises(ErreurSignature) as refus:
        _service(faux).creer_webhook("https://crm.test/x", "ws_1")
    assert refus.value.statut == 403


def test_supprimer_un_webhook_deja_parti_ne_leve_pas():
    faux = FauxYousign(reponses={"DELETE /webhooks/wh_1": lambda _r: httpx.Response(404)})
    _service(faux).supprimer_webhook("wh_1")


def test_le_webhook_existe_ou_non():
    faux = FauxYousign(reponses={"GET /webhooks": lambda _r: httpx.Response(200, json={"data": [{"id": "wh_1"}]})})
    assert _service(faux).webhook_existe("wh_1") is True
    assert _service(faux).webhook_existe("wh_2") is False


def test_un_type_inconnu_ne_montre_pas_sa_valeur_d_enum() -> None:
    """Le titre est lu par le client dans l'objet de son e-mail : une valeur
    d'enum n'y a pas sa place."""
    assert titre_du_document("rapport_lcb_ft") == "Contrôle LCB-FT client"
    assert titre_du_document("type_a_venir") == "Document à signer"


def test_le_der_se_nomme_der() -> None:
    """« DER » et non « EER » : c'est ce que
    le client lit dans l'objet de son mail de signature."""
    assert titre_du_document("der") == "Document d'entrée en relation (DER)"
