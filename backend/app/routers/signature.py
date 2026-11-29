"""Le rappel du prestataire de signature : « untel a signé ».

**Le sens montant de Yousign, et la seule route de ce fichier.** Le sens
descendant (envoyer un document en signature) vit dans
`routers/reglementaire.py` et `services/signature_yousign.py`.

Publique par construction, comme le portail de dépôt : le prestataire n'a pas
de compte chez nous et ne peut pas s'authentifier. Elle est gardée par la
signature HMAC de l'abonnement, pas par un jeton de session.

**Ce rappel ne pilote pas le cycle, il l'accélère.** Il appelle
`cycle_signature.constater_et_conclure`, la même fonction que le conseiller :
le geste manuel reste vrai, le prestataire lui évite d'avoir à le
faire. Sans webhook joignable, rien n'est perdu - le conseiller constate à la
main.

**Un rappel qui conclut rapatrie le PDF signé** : la version
signée du prestataire est écrite en Storage (`{id}-signe.pdf`) et devient la
plus officielle, servie partout (drive client compris). AU MIEUX,
après le commit : le statut `signe` est acquis même si le téléchargement
échoue, l'échec se journalise (`pdf_signe_non_recupere`).

**Ce qu'il ne fait pas, délibérément** : il ne refuse pas, il n'expire pas, il
refuse pas le document à la place du conseiller : c'est sa
décision, pas un statut à recopier d'un prestataire. Ces événements préviennent l'expéditeur dans la
cloche et le conseiller tranche.

**Un rappel perdu se rattrape** : la relecture
de secours (`relecture_signatures.relire`, toutes les 10 min) conclut par la
même fonction (`cycle_signature.conclure_demande`) et partage d'ici la
recherche des documents et le rapatriement des PDF signés.

**Une adresse par compte.** Chaque cabinet a son abonnement
Yousign, créé par le code à l'onboarding : l'URL porte un jeton non
devinable qui désigne le compte, donc son secret HMAC. Il n'y a ni route
globale ni passe-droit pour le bac à sable.
"""

import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from sqlalchemy.dialects.postgresql import insert as pg_insert
from starlette.concurrency import run_in_threadpool

from app.db import SessionDep
from app.erreurs import ErreurApi
from app.models.compte_signature import EvenementWebhookSignature
from app.services import compte_signature, cycle_signature, relecture_signatures

logger = logging.getLogger("crm.signature")

router_public = APIRouter(prefix="/signature")

# L'en-tête et le format sont ceux du prestataire (doc « Handling Webhooks ») :
# HMAC SHA-256 du corps BRUT, en hexadécimal, préfixé `sha256=`.
ENTETE_SIGNATURE = "x-yousign-signature-256"

# Calendrier de retentative Yousign : 2 min, 6 min, 30 min, 1 h, 5 h, 18 h, 1 j, 2 j.
# raccourci: la table n'est jamais purgée (quelques lignes par signature) ;
# purger au-delà de FENETRE_REJEU_SECONDES si elle grossit.
FENETRE_REJEU_SECONDES = 5 * 24 * 3600


def _corps_authentique(brut: bytes, entete: str, secret: str) -> bool:
    """`hmac.compare_digest` lève `TypeError` (500) sur deux `str` dès que
    l'un porte un caractère hors ASCII : un en-tête forgé ne doit jamais
    pouvoir provoquer une erreur serveur. Comparaison en octets, `latin-1`
    (l'encodage des en-têtes HTTP) pour l'en-tête reçu."""
    attendu = "sha256=" + hmac.new(secret.encode(), brut, hashlib.sha256).hexdigest()
    return hmac.compare_digest(entete.encode("latin-1", errors="replace"), attendu.encode())


def _demande_du_corps(evenement: dict) -> dict:
    """L'objet `signature_request`, quelle que soit sa profondeur.

    Le prestataire l'imbrique sous `data`. La racine est acceptée aussi : elle
    ne coûte rien et couvre un rejeu manuel ou une version d'API qui livrerait
    à plat. Chercher l'identifiant à la racine seule ferait passer tous les
    événements en 200 sans rien changer, sans qu'aucun test ne puisse
    l'attraper s'ils fabriquent tous le corps au format que le code attend."""
    donnees = evenement.get("data")
    if isinstance(donnees, dict) and isinstance(donnees.get("signature_request"), dict):
        return donnees["signature_request"]
    demande = evenement.get("signature_request")
    return demande if isinstance(demande, dict) else {}


def _email_du_signataire(evenement: dict) -> str:
    """L'adresse portée par `data.signer.info.email` (schéma `Signer` de
    l'API v3). C'est elle, et rien d'autre, qui dit LEQUEL des signataires a
    signé : chez nous un document en porte plusieurs."""
    donnees = evenement.get("data")
    signataire = donnees.get("signer") if isinstance(donnees, dict) else None
    if not isinstance(signataire, dict):
        return ""
    info = signataire.get("info")
    brut = info.get("email") if isinstance(info, dict) else None
    return (brut or "").strip().lower()


@router_public.post("/webhook/{jeton}")
async def rappel_prestataire(jeton: str, requete: Request, session: SessionDep) -> dict:
    """Reçoit un événement Yousign pour LE compte que le jeton désigne, et
    constate ce qu'il annonce. HMAC toujours exigé : sans lui, un POST
    anonyme suffirait à déclarer un document signé. Réponse toujours brève :
    Yousign attend un 2xx en moins d'une seconde.

    Un `event_id` déjà vu ou un `event_time` de plus de 5 jours : 200 sans
    effet."""
    compte = compte_signature.compte_par_jeton(session, jeton)
    if compte is None:
        raise ErreurApi("webhook_inconnu", "Adresse de rappel inconnue.", 404)
    brut = await requete.body()
    secret = compte_signature.secret_du_webhook(compte)
    if not secret or not _corps_authentique(brut, requete.headers.get(ENTETE_SIGNATURE, ""), secret):
        raise ErreurApi(
            "signature_webhook_invalide",
            "Rappel de signature refusé : signature HMAC invalide.",
            401,
        )

    try:
        evenement = json.loads(brut)
    except (ValueError, TypeError):
        raise ErreurApi(
            "corps_illisible", "Corps de rappel illisible.", 400
        ) from None
    if not isinstance(evenement, dict):
        raise ErreurApi("corps_illisible", "Corps de rappel illisible.", 400)

    # Rejeu : le HMAC couvre le corps, donc
    # `event_id` et `event_time` ; ils se lisent après lui. Yousign retente
    # 8 fois sur environ 4 jours avec les MÊMES valeurs : la fenêtre est de
    # 5 jours, et le même `event_id` n'agit qu'une fois PAR COMPTE (deux
    # cabinets peuvent partager un espace Yousign).
    event_id = evenement.get("event_id")
    try:
        emis_le = int(evenement.get("event_time"))
    except (TypeError, ValueError, OverflowError):
        emis_le = None
    if not isinstance(event_id, str) or not event_id or emis_le is None:
        raise ErreurApi("corps_illisible", "Corps de rappel illisible.", 400)
    if time.time() - emis_le > FENETRE_REJEU_SECONDES:
        return {"recu": True, "ignore": "trop_ancien"}
    nouveau = session.execute(
        pg_insert(EvenementWebhookSignature)
        .values(event_id=event_id, compte_id=compte.id)
        .on_conflict_do_nothing(index_elements=["compte_id", "event_id"])
        .returning(EvenementWebhookSignature.event_id)
    ).scalar_one_or_none()
    if nouveau is None:
        return {"recu": True, "ignore": "doublon"}

    reference = _demande_du_corps(evenement).get("id")
    documents = relecture_signatures.documents_de_la_demande(session, compte, reference)
    if documents is None:
        # Demande d'un autre outil, d'un autre workspace, ou d'un envoi dont la
        # référence n'a pas pu s'écrire : ce n'est pas une erreur chez nous.
        session.commit()
        return {"recu": True, "connu": False}
    if not documents:
        # Déjà signé à la main, renvoyé à l'édition, ou enveloppe close. Le
        # geste du conseiller fait foi, un rappel en retard ne le défait pas.
        session.commit()
        return {"recu": True, "connu": True, "applique": False}

    nom_evenement = evenement.get("event_name")
    # LA DATE DU GESTE, PAS CELLE DE LA RÉCEPTION : signe_le lit
    # l'horodatage du prestataire. Sinon un rappel retenté deux jours plus
    # tard daterait la signature du jour de sa réception. `event_time` est
    # couvert par le HMAC ; jour de Paris, borné à
    # aujourd'hui (une horloge du prestataire en avance ne date pas du futur).
    jour = relecture_signatures.jour_du_geste(datetime.fromtimestamp(emis_le, timezone.utc))
    if nom_evenement == "signer.done":
        # Un signataire signe TOUS ses documents de l'enveloppe d'un coup
        # chez le prestataire : l'événement vaut pour chacun où son adresse
        # est attendue.
        # Même fonction que la relecture d'une demande en cours.
        applique = relecture_signatures.constater_par_adresse(
            session, documents, _email_du_signataire(evenement), jour
        )
    elif nom_evenement == "signature_request.done":
        # Le prestataire affirme que TOUS ont signé : même geste que la
        # confirmation en bloc du conseiller. C'est le filet quand un
        # `signer.done` s'est perdu - sans lui, un document signé chez le
        # prestataire resterait en attente chez nous. Même fonction que la
        # relecture de secours (`relecture_signatures.relire`).
        applique = bool(cycle_signature.conclure_demande(session, documents, jour))
    elif nom_evenement in relecture_signatures.FIN_PAR_EVENEMENT:
        # Refus, expiration, annulation chez le prestataire : AUCUN statut ne
        # bouge, le refus est une décision du conseiller. On le
        # prévient dans la cloche : au seul journal, ces événements ne
        # seraient lus par personne.
        relecture_signatures.notifier_fin(
            session, compte, reference, relecture_signatures.FIN_PAR_EVENEMENT[nom_evenement]
        )
        applique = False
    else:
        # `activated`, et tout le reste : reçus, tracés, sans effet.
        logger.info(
            "Rappel Yousign %s sur la demande %s : sans effet.",
            nom_evenement,
            reference,
        )
        applique = False

    # LE PDF SIGNÉ REMPLACE LA VERSION EN LIGNE : c'est la version la plus
    # officielle. Les
    # documents CONCLUS par ce rappel, relevés AVANT le commit (après, les
    # objets sont expirés) ; le téléchargement part APRÈS le commit : le
    # statut `signe` est acquis quoi qu'il arrive chez le prestataire.
    conclus = [document.id for document in documents if document.statut == "signe"]
    session.commit()
    if applique and conclus:
        # `archiver_pdfs_signes` est SYNCHRONE (connexion Yousign, sleeps
        # sur 429, téléchargement) : l'appeler tel quel gèlerait l'unique
        # worker uvicorn le temps de l'appel. Pas de `BackgroundTasks` :
        # la session SQL de la requête serait fermée avant que le thread
        # ne l'utilise (elle lit `documents_ordonnes` avec `session`).
        await run_in_threadpool(
            relecture_signatures.archiver_pdfs_signes, session, compte, reference, conclus
        )
    return {"recu": True, "connu": True, "applique": applique}

