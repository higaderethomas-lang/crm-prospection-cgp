"""La relecture de secours des demandes Yousign (`python -m app.relire_signatures`),
avec son recul sur panne.

Elle dit trois choses :

1. **Elle conclut comme le rappel**, par la même fonction : une demande signée
   chez Yousign dont le rappel s'est perdu devient signée chez nous, le PDF
   signé est rapatrié ; le rappel qui arrive après ne fait rien.
2. **Une panne arrête le compte, elle ne le casse pas** : un seul appel, le
   compte reste `connecte`, aucune session rouverte.
3. **Elle rattrape le PDF signé manquant** et prévient d'une demande close
   chez Yousign sans toucher au statut.
"""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.compte_signature import CompteSignature
from app.models.notification import Notification
from app.models.reglementaire import DocumentGenere, EnveloppeSignature
from tests.socle import ID_UTILISATEUR_DEV
from app.services import chiffrement, mentions_legales, relecture_signatures
from app.services.horloge import aujourdhui_paris
from app.models.organisation import Utilisateur
from tests.faux_yousign import FauxYousign, brancher
from tests.test_signature_webhook import (  # noqa: F401 (fixtures)
    JETON,
    REFERENCE,
    SECRET,
    _appeler,
    _document_en_signature,
    _evenement,
    dossier,
    stockage_muet,
)

DEMANDE = f"/signature_requests/{REFERENCE}"


@pytest.fixture
def compte(session: SessionSql, monkeypatch) -> CompteSignature:
    """Le compte Yousign du cabinet de dev, CONNECTÉ, parlé par le faux
    Yousign (`brancher`). L'envoi reste manuel : la référence est posée à la
    main par `_document_en_signature`."""
    cabinet = mentions_legales.cabinet_de(session, session.get(Utilisateur, ID_UTILISATEUR_DEV))
    maintenant = datetime.now(timezone.utc)
    compte = CompteSignature(
        cabinet_id=cabinet.id, email_chiffre=chiffrement.chiffrer("t@cabinet.test"),
        mot_de_passe_chiffre=chiffrement.chiffrer("m"), workspace_id="ws_1", workspace_nom="Siège",
        webhook_id="wh_1", webhook_secret_chiffre=chiffrement.chiffrer(SECRET),
        jeton_webhook=JETON, consentement_le=maintenant, dernier_controle_le=maintenant,
        etat="connecte",
    )
    session.add(compte)
    session.flush()
    monkeypatch.setattr("app.services.enveloppe_signature.service_signature_configure", lambda *_: None)
    return compte


@pytest.fixture
def coffre(monkeypatch) -> dict:
    """Le Storage des PDF signés, en mémoire."""
    signes: dict[uuid.UUID, bytes] = {}
    monkeypatch.setattr(
        "app.services.stockage_documents.enregistrer_pdf_signe",
        lambda document_id, contenu: signes.__setitem__(document_id, contenu),
    )
    monkeypatch.setattr("app.services.stockage_documents.lire_pdf_signe", signes.get)
    return signes


def _reponses(statut: str = "done", signe_le: str | None = None) -> dict:
    return {
        f"GET {DEMANDE}": lambda _r: httpx.Response(200, json={"id": REFERENCE, "status": statut}),
        f"GET {DEMANDE}/recipients": lambda _r: httpx.Response(
            200, json={"data": [{"email": "pascal@exemple.com", "signedAt": signe_le}]}
        ),
        f"GET {DEMANDE}/documents": lambda _r: httpx.Response(
            200, json={"data": [{"name": "Rapport.pdf", "isAttachment": False}]}
        ),
        f"GET {DEMANDE}/documents/download": lambda _r: httpx.Response(
            200, content=b"%PDF-signe", headers={"content-type": "application/pdf"}
        ),
    }


def _un_client(client, session, dossier) -> dict:
    return _document_en_signature(
        client, session, dossier, [{"nom": "Lambert Pascal", "email": "pascal@exemple.com"}]
    )


def test_la_passe_conclut_une_demande_signee_comme_le_rappel(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch
):
    envoye = _un_client(client, session, dossier)
    hier = datetime.now(timezone.utc) - timedelta(days=1)
    faux = brancher(monkeypatch, FauxYousign(reponses=_reponses("done", hier.isoformat())))

    bilan = relecture_signatures.relire(session)

    assert bilan["conclues"] == 1
    relu = client.get(f"/api/v1/documents-reglementaires/{envoye['id']}").json()
    assert relu["statut"] == "signe"
    assert relu["signe_le"] == aujourdhui_paris(hier).isoformat()
    session.expire_all()
    assert session.execute(
        sa.select(EnveloppeSignature.statut).where(
            EnveloppeSignature.reference_signature_externe == REFERENCE
        )
    ).scalar_one() == "signee"
    assert coffre == {uuid.UUID(envoye["id"]): b"%PDF-signe"}
    assert faux.connexions == 1

    # Le rappel qui arrive ensuite ne conclut rien de plus.
    rappel = _appeler(client, _evenement("signature_request.done"))
    assert rappel.json() == {"recu": True, "connu": True, "applique": False}
    session.expire_all()


def _seconde_enveloppe(session, dossier) -> None:
    """Une seconde demande en attente, relue APRÈS la première."""
    session.add(EnveloppeSignature(
        personne_id=dossier["personne"].id, nom="Seconde", statut="envoyee",
        reference_signature_externe="sr_seconde", envoyee_par=ID_UTILISATEUR_DEV,
        updated_at=datetime.now(timezone.utc) + timedelta(hours=1),
    ))
    session.commit()


def _maintenance(_r):
    return httpx.Response(
        503, headers={"content-type": "text/html"},
        text="<html>Maintenance <a href='/authentication/logout'>x</a></html>",
    )


def _rythme(_r):
    return httpx.Response(429, json={"message": "Too Many Requests"})


def _coupure(requete):
    raise httpx.ConnectError("coupure", request=requete)


@pytest.mark.parametrize("panne", [_maintenance, _rythme, _coupure])
def test_une_panne_sur_la_premiere_demande_arrete_le_compte_sans_le_casser(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch, panne
):
    _un_client(client, session, dossier)
    _seconde_enveloppe(session, dossier)
    reponses = _reponses()
    reponses[f"GET {DEMANDE}"] = panne
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses))

    bilan = relecture_signatures.relire(session)

    assert bilan["comptes_en_panne"] == 1
    appels = [a for a in faux.appels if a[1].startswith("/signature_requests")]
    # Rien sur la seconde demande ; un seul appel sur une panne (un 429 garde
    # ses deux reprises dans l'appel, `_REPRISES_429`).
    assert set(appels) == {("GET", DEMANDE)}
    assert len(appels) == (3 if panne is _rythme else 1)
    assert faux.connexions == 1
    session.expire_all()
    assert session.get(CompteSignature, compte.id).etat == "connecte"


def test_un_pdf_signe_manquant_est_rapatrie_par_la_passe(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch
):
    """Le rappel a conclu mais le téléchargement a échoué : la passe
    retélécharge et apparie avec la même garde."""
    envoye = _un_client(client, session, dossier)
    reponses = _reponses("done")
    reponses[f"GET {DEMANDE}/documents/download"] = lambda _r: httpx.Response(500, text="panne")
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses))
    assert _appeler(client, _evenement("signature_request.done")).json()["applique"] is True
    assert coffre == {}

    faux.reponses = _reponses("done")
    # Une enveloppe signée ne se revérifie qu'après six heures.
    assert relecture_signatures.relire(session)["pdf_rapatries"] == 0
    session.execute(
        sa.update(EnveloppeSignature)
        .where(EnveloppeSignature.reference_signature_externe == REFERENCE)
        .values(updated_at=datetime.now(timezone.utc) - timedelta(hours=7))
    )
    session.commit()
    bilan = relecture_signatures.relire(session)

    assert bilan["pdf_rapatries"] == 1
    assert coffre == {uuid.UUID(envoye["id"]): b"%PDF-signe"}
    # Le PDF présent, la passe suivante n'ouvre même pas de session.
    avant = faux.connexions
    relecture_signatures.relire(session)
    assert faux.connexions == avant


def test_un_refus_metier_de_la_conclusion_ne_bloque_pas_le_compte(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch
):
    """Une conclusion refusée (`pas_de_pipe`...) ne doit pas laisser la
    demande en tête de file, ni le compte bloqué à chaque passe."""
    from app.erreurs import ErreurApi

    _un_client(client, session, dossier)
    _seconde_enveloppe(session, dossier)

    def refus(*_a, **_kw):
        raise ErreurApi("pas_de_pipe", "Aucun pipe.", 409)

    monkeypatch.setattr("app.services.cycle_signature.conclure_demande", refus)
    faux = brancher(monkeypatch, FauxYousign(reponses=_reponses("done")))
    releve = sa.select(EnveloppeSignature.updated_at).where(
        EnveloppeSignature.reference_signature_externe == REFERENCE
    )
    avant = session.execute(releve).scalar_one()

    relecture_signatures.relire(session)

    assert ("GET", "/signature_requests/sr_seconde") in faux.appels
    session.expire_all()
    assert session.execute(releve).scalar_one() > avant, "passée en fin de file"


def test_une_demande_supprimee_chez_yousign_previent_sans_rien_changer(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch
):
    envoye = _un_client(client, session, dossier)
    brancher(monkeypatch, FauxYousign(reponses=_reponses("deleted")))

    relecture_signatures.relire(session)
    relecture_signatures.relire(session)

    session.expire_all()
    notifications = list(session.execute(
        sa.select(Notification).where(Notification.type == "signature_yousign")
    ).scalars())
    assert len(notifications) == 1 and notifications[0].titre.startswith("Signature annulée")
    assert session.get(DocumentGenere, uuid.UUID(envoye["id"])).statut == "envoye_signature"


def test_le_cron_s_importe_seul():
    """`python -m app.relire_signatures` part d'un interpréteur neuf : la suite,
    elle, a déjà chargé `app.main`, et un import circulaire n'y casse rien."""
    import subprocess
    import sys

    sortie = subprocess.run(
        [sys.executable, "-c", "import app.relire_signatures"],
        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1],
    )
    assert sortie.returncode == 0, sortie.stderr[-800:]


def test_un_compte_a_reconnecter_n_est_pas_relu(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch
):
    _un_client(client, session, dossier)
    compte.etat = "a_reconnecter"
    session.commit()
    faux = brancher(monkeypatch, FauxYousign(reponses=_reponses("done")))
    relecture_signatures.relire(session)
    assert faux.connexions == 0


@pytest.mark.parametrize("comptes,en_panne,note", [
    (0, 0, True),   # rien à relire : le cron a tourné
    (2, 1, True),   # un compte relu sans panne
    (2, 2, False),  # tous en panne : rien n'a été relu
])
def test_le_battement_ne_se_note_pas_si_tous_les_comptes_sont_en_panne(
    monkeypatch, comptes, en_panne, note
):
    """Le battement dit « la relecture tourne » : noté alors que Yousign était
    en panne pour chaque compte, il masquerait une relecture qui ne lit rien."""
    import contextlib

    from app import relire_signatures

    notes: list[str] = []
    monkeypatch.setattr(relire_signatures, "configurer_journalisation_cron", lambda: None)
    monkeypatch.setattr(relire_signatures, "Session", contextlib.nullcontext)
    monkeypatch.setattr(relire_signatures, "noter_passage", notes.append)
    monkeypatch.setattr(relecture_signatures, "relire", lambda session: {
        "comptes": comptes, "relues": 0, "conclues": 0, "notifiees": 0,
        "pdf_rapatries": 0, "comptes_en_panne": en_panne,
    })
    relire_signatures.principal()
    assert notes == (["relire_signatures"] if note else [])


# --- Conclusion automatique d'une enveloppe -----------------------------------
# Le statut des documents se met à jour automatiquement dès que les deux
# signataires, CGP et client, ont signé (compteurs 0/2 puis 2/2). Le dossier
# est alors validé automatiquement, sans cliquer sur Confirmer. Le cas
# testé : DEUX documents dans l'enveloppe, le conseiller et le client
# sur chacun, donc un compteur « n/2 » par signataire.


def _deux_documents(client, session, dossier, monkeypatch) -> dict:
    """L'enveloppe de conformité client : lettre de mission et DER,
    conseiller puis client sur chacun."""
    from tests.test_signature_webhook import _envoyer_enveloppe_de_deux

    envoi = _envoyer_enveloppe_de_deux(client, session, dossier)
    [conseiller] = [
        s["email"] for s in envoi["signataires"][0]["signataires"] if s["personne_id"] is None
    ]
    return {**envoi, "conseiller": conseiller.lower(), "client": "bruno@exemple.com"}


def _recipients(*signes: tuple[str, str | None]):
    return lambda _r: httpx.Response(
        200, json={"data": [{"email": e, "signedAt": s} for e, s in signes]}
    )


def _etat_aval(client, session, dossier, envoi) -> dict:
    """Tout ce que « Confirmer » change, lu d'un coup : c'est ce que la voie
    automatique doit reproduire à l'identique."""
    from app.models.crm import Opportunite, Personne

    session.expire_all()
    personne_id = dossier["personne"].id
    enveloppe = next(
        e
        for e in client.get(f"/api/v1/personnes/{personne_id}/enveloppes-signature").json()["elements"]
        if e["id"] == str(envoi["enveloppe_id"])
    )
    opportunite = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == personne_id)
    ).scalar_one()
    return {
        "enveloppe": enveloppe["statut"],
        "documents": [d["statut"] for d in enveloppe["documents"]],
        "compteurs": {s["email"].lower(): f"{s['signes']}/{s['documents']}" for s in enveloppe["signataires"]},
        "etape": opportunite.etape,
        "opportunite": opportunite.statut,
        "personne": session.get(Personne, personne_id).statut,
    }


@pytest.mark.parametrize("voie", ["rappel", "relecture", "confirmer"])
def test_les_deux_signatures_valident_le_dossier_comme_confirmer(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch, voie
):
    """Les trois voies de conclusion (le rappel du prestataire, la relecture
    de secours, le clic « Confirmer ») laissent le dossier dans le MÊME état :
    documents signés, compteurs 2/2, enveloppe signée, pipe inchangé. Et un
    événement rejoué, une
    relecture qui repasse derrière, n'y changent rien."""
    envoi = _deux_documents(client, session, dossier, monkeypatch)
    hier = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    reponses = _reponses("done")
    reponses[f"GET {DEMANDE}/recipients"] = _recipients(
        (envoi["conseiller"], hier), (envoi["client"], hier)
    )
    brancher(monkeypatch, FauxYousign(reponses=reponses))
    assert _etat_aval(client, session, dossier, envoi)["compteurs"] == {
        envoi["conseiller"]: "0/2", envoi["client"]: "0/2",
    }

    if voie == "rappel":
        _appeler(client, _evenement("signer.done", envoi["conseiller"]))
        intermediaire = _etat_aval(client, session, dossier, envoi)
        assert intermediaire["compteurs"] == {envoi["conseiller"]: "2/2", envoi["client"]: "0/2"}
        assert intermediaire["documents"] == ["envoye_signature", "envoye_signature"]
        _appeler(client, _evenement("signer.done", envoi["client"]))
    elif voie == "relecture":
        assert relecture_signatures.relire(session)["conclues"] == 1
    else:
        r = client.post(
            f"/api/v1/enveloppes-signature/{envoi['enveloppe_id']}/confirmer",
            json={"date_signature": aujourdhui_paris().isoformat()},
        )
        assert r.status_code == 200, r.text

    attendu = {
        "enveloppe": "signee",
        "documents": ["signe", "signe"],
        "compteurs": {envoi["conseiller"]: "2/2", envoi["client"]: "2/2"},
        "etape": "r1",
        "opportunite": "en_cours",
        "personne": "prospect",
    }
    assert _etat_aval(client, session, dossier, envoi) == attendu

    # Idempotent : les deux rappels rejoués, puis une relecture qui repasse.
    _appeler(client, _evenement("signer.done", envoi["client"]))
    _appeler(client, _evenement("signature_request.done"))
    relecture_signatures.relire(session)
    assert _etat_aval(client, session, dossier, envoi) == attendu


def test_la_passe_remonte_les_signatures_que_le_rappel_a_perdues(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch
):
    """Sans rappel (webhook injoignable, `signer.done` perdu), une relecture
    qui ne regarderait que les demandes TERMINÉES laisserait à 0/2 le
    conseiller qui a signé. Elle relit les signataires d'une demande en cours et
    constate chacun, par le même point de passage que le rappel ; la dernière
    signature conclut, même si Yousign dit encore `ongoing`."""
    envoi = _deux_documents(client, session, dossier, monkeypatch)
    hier = datetime.now(timezone.utc) - timedelta(days=1)
    reponses = _reponses("ongoing")
    reponses[f"GET {DEMANDE}/recipients"] = _recipients(
        (envoi["conseiller"].upper(), hier.isoformat()), (envoi["client"], None)
    )
    faux = brancher(monkeypatch, FauxYousign(reponses=reponses))

    relecture_signatures.relire(session)

    etat = _etat_aval(client, session, dossier, envoi)
    assert etat["compteurs"] == {envoi["conseiller"]: "2/2", envoi["client"]: "0/2"}
    assert etat["documents"] == ["envoye_signature", "envoye_signature"]
    rapport = client.get(f"/api/v1/documents-reglementaires/{envoi['rapport']}").json()
    assert [s["signe_le"] for s in rapport["signataires"] if s["personne_id"] is None] == [
        aujourdhui_paris(hier).isoformat()
    ]

    # Le client signe ; Yousign n'a pas encore basculé la demande en `done`.
    faux.reponses[f"GET {DEMANDE}/recipients"] = _recipients(
        (envoi["conseiller"], hier.isoformat()), (envoi["client"], hier.isoformat())
    )
    relecture_signatures.relire(session)

    etat = _etat_aval(client, session, dossier, envoi)
    assert etat["compteurs"] == {envoi["conseiller"]: "2/2", envoi["client"]: "2/2"}
    assert etat["documents"] == ["signe", "signe"]
    assert etat["enveloppe"] == "signee"
    # Le PDF signé n'est pas pris sur une demande encore `ongoing` ; la passe
    # suivante, Yousign passé à `done`, le rapatrie sans attendre six heures.
    assert ("GET", f"{DEMANDE}/documents/download") not in faux.appels
    faux.reponses[f"GET {DEMANDE}"] = _reponses("done")[f"GET {DEMANDE}"]
    relecture_signatures.relire(session)
    assert ("GET", f"{DEMANDE}/documents/download") in faux.appels
    # Le rappel qui finit par arriver ne conclut rien de plus.
    assert _appeler(client, _evenement("signature_request.done")).json()["applique"] is False
    assert _etat_aval(client, session, dossier, envoi)["documents"] == ["signe", "signe"]
