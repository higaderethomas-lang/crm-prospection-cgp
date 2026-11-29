"""Yousign par le compte WEB du cabinet (mode session).

Chaque cabinet apporte SON compte Yousign : ce module parle
à l'API de l'application web de Yousign avec la session de ce compte
(`yousign_session.py`), sans offre API ni clé. L'API publique v3 et une
configuration globale `YOUSIGN_*` ne sont pas utilisées.

**Ce module n'existe que derrière `ServiceSignature`**
(`signature_electronique.py`) : envoyer, annuler, télécharger les signés.
Il porte aussi les appels de l'onboarding (compte, espaces, quota,
webhook), que seul `services/compte_signature.py` appelle.

**Une panne ne casse jamais l'envoi.** `envoyer` rend `None` et le trace,
le brouillon est retiré, le document reste `envoye_signature`. Quand c'est
la SESSION qui est refusée (mot de passe changé chez Yousign), `au_refus`
est appelé : le compte passe « à reconnecter ».

**Pas d'ancre dans nos PDF** (rendus par Chromium depuis l'éditeur) : un
champ explicite par (document x signataire qui le signe), sur la dernière
page, décalé d'un signataire à l'autre.

**Ce qui n'est plus transmis en mode session** : le nom d'expéditeur et
les textes d'e-mail (le compte EST celui du cabinet : Yousign signe déjà
de son nom) ; la date d'expiration (voir `raccourci:` dans `envoyer`).
"""

import io
import logging
from collections.abc import Callable
from datetime import datetime, timezone

import httpx
import pdfplumber

from app.erreurs import ErreurApi
from app.services import stockage_documents
from app.services.signature_electronique import DemandeSignature, DocumentASigner
from app.services.yousign_session import (
    CompteSansMotDePasse,
    DoubleAuthentification,
    ErreurSignature,
    IdentifiantsRefuses,
    PrestataireInjoignable,
    SessionExpiree,
    SessionYoutrust,
    _eclater_le_paquet,
)

logger = logging.getLogger("crm.signature")

# Les seuls refus qui mettent le compte « à reconnecter » (`_signaler`).
_REFUS_DU_COMPTE = (IdentifiantsRefuses, DoubleAuthentification, CompteSansMotDePasse)

# Le vocabulaire de l'écran de préparation de Yousign : sans lui, l'API
# répond « DraftType must be either in payload, either in request parameters ».
_TYPE_BROUILLON = "signature_request"

# Champ de signature, en points, origine en haut à gauche (A4 = 595 x 842) :
# bas de la dernière page, colonne de gauche, décalé de 50 par signataire.
CHAMP_SIGNATURE = {"type": "signature", "x": 77, "y": 700, "width": 120, "height": 40}

# Les événements de notre abonnement, tels que mesurés sur un vrai compte.
# Seuls `signer.done` et `signature_request.done` agissent
# (`routers/signature.py`) ; les autres sont reçus et journalisés.
EVENEMENTS_WEBHOOK = (
    "signature_request.activated",
    "signature_request.done",
    "signature_request.expired",
    "signature_request.approved",
    "signature_request.declined",
    "signature_request.canceled",
    "signer.done",
    "signer.declined",
)
DESCRIPTION_WEBHOOK = "CRM Prospection : signature électronique"


def ouvrir_session(email: str, mot_de_passe: str) -> SessionYoutrust:
    """Point d'injection unique : les tests le remplacent par un faux
    Yousign (`tests/faux_yousign.py`), la suite n'ouvre jamais de vraie
    session (`tests/conftest.py`).

    raccourci: une connexion neuve par opération (envoi, annulation,
    rapatriement, onboarding). Plafond : Yousign compte les connexions, un
    cabinet qui envoie des dizaines d'enveloppes par heure pourrait être
    bridé (429 à la connexion). Upgrade : un cache de sessions par
    `compte_signature.id`, vidé quand les accès changent."""
    return SessionYoutrust(email, mot_de_passe)


def _prenom_nom(nom_complet: str) -> tuple[str, str]:
    """Yousign veut un prénom et un nom, nous stockons un nom d'affichage.
    Le premier mot fait le prénom, le reste le nom ; seuls lettres, espace,
    tiret et apostrophe passent (le reste fait refuser la demande)."""
    propre = "".join(c if (c.isalpha() or c in " -'") else " " for c in nom_complet)
    morceaux = propre.split()
    if not morceaux:
        return ("Client", "Client")
    if len(morceaux) == 1:
        return (morceaux[0], morceaux[0])
    return (morceaux[0], " ".join(morceaux[1:]))


def _instant_iso(brut) -> datetime | None:
    """Un horodatage ISO 8601 du prestataire (`2026-09-28T10:15:00+00:00`, ou
    en `Z`), `None` s'il est absent ou illisible. Sans fuseau : UTC."""
    if not isinstance(brut, str) or not brut.strip():
        return None
    try:
        lu = datetime.fromisoformat(brut.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return lu if lu.tzinfo else lu.replace(tzinfo=timezone.utc)


def _nombre_de_pages(pdf: bytes) -> int:
    """La dernière page, où sont les blocs de signature. 1 si illisible :
    Yousign refusera lui-même un PDF cassé, avec son message."""
    try:
        with pdfplumber.open(io.BytesIO(pdf)) as lu:
            return max(1, len(lu.pages))
    except Exception:
        return 1


class ServiceYousign:
    """L'adaptateur en service quand le cabinet a un compte Yousign."""

    def __init__(
        self,
        session: SessionYoutrust,
        workspace_id: str,
        au_refus: Callable[[str], None] | None = None,
    ) -> None:
        self._session = session
        self._workspace_id = workspace_id
        self._au_refus = au_refus
        # Les pièces jointes du dernier `envoyer` que Yousign a refusées.
        self.pieces_refusees: list[str] = []

    def _signaler(self, erreur: Exception) -> None:
        """Le compte passe « à reconnecter » sur un refus de CONNEXION du compte
        et sur lui seul : identifiants refusés par l'écran, double
        authentification, compte Google. Une panne, un 429, une session qui ne
        se confirme pas ou qui se reperd après une reconnexion réussie ne disent
        rien des accès (sans cette borne, une panne a fait rouvrir des
        milliers de sessions en quelques heures)."""
        if isinstance(erreur, _REFUS_DU_COMPTE) and self._au_refus is not None:
            try:
                self._au_refus(str(erreur))
            except Exception:
                # `au_refus` écrit en base : une panne là-dedans ne doit
                # jamais faire remonter d'exception à travers `envoyer`,
                # `annuler` ou `telecharger_documents_signes` (contrat « ne
                # lève jamais »).
                logger.exception("Signature : le rappel au_refus a levé, compte non signalé à reconnecter.")

    # --- ServiceSignature ------------------------------------------------

    def envoyer(self, demande: DemandeSignature) -> str | None:
        """Dépose l'enveloppe chez Yousign et rend la référence de la
        demande, ou `None` sans jamais lever.

        raccourci: `demande.expire_le` n'est pas transmis, l'appel de
        l'API web qui pose l'échéance n'a pas été mesuré. Plafond : la
        demande n'expire chez Yousign qu'à son défaut ; l'échéance et la
        relance restent tenues chez nous. Upgrade : mesurer
        l'appel sur un vrai compte et le poser ici."""
        destinataires = [(nom, email) for nom, email in demande.signataires if email]
        if not destinataires or not demande.documents:
            logger.info(
                "Enveloppe « %s » : aucun signataire avec adresse ou aucun document, envoi manuel.",
                demande.nom,
            )
            return None
        demande_id: str | None = None
        try:
            # Tous les PDF AVANT le premier appel : un document sans PDF ne
            # fait pas une demande à trous, et une panne de Storage reste
            # dans ce filet.
            pdfs: list[tuple[DocumentASigner, bytes]] = []
            for document in demande.documents:
                pdf = stockage_documents.lire_pdf(document.document_id)
                if pdf is None:
                    logger.warning(
                        "Enveloppe « %s » : aucun PDF stocké pour %s, rien n'est parti chez Yousign.",
                        demande.nom, document.document_id,
                    )
                    return None
                pdfs.append((document, pdf))

            demande_id = self._session.demander(
                "POST", "/signature_requests",
                json={"timezone": "Europe/Paris", "workspaceId": self._workspace_id},
                attendu=(201,),
            ).json()["id"]

            deposes: list[tuple[DocumentASigner, str, int]] = []
            for document, pdf in pdfs:
                depose = self._session.demander(
                    "POST", f"/signature_requests/{demande_id}/documents",
                    fichiers={"file": (f"{document.titre}.pdf", pdf, "application/pdf")},
                    attendu=(201,),
                ).json()
                deposes.append((document, depose["id"], _nombre_de_pages(pdf)))

            # Les pièces refusées se DISENT à l'appelant : la demande part
            # sans elles, comme avant, mais
            # l'envoi le rapporte au lieu de le taire dans un journal.
            self.pieces_refusees = [
                nom_fichier
                for nom_fichier, contenu in demande.pieces_jointes
                if not self._joindre(demande_id, demande.nom, nom_fichier, contenu)
            ]

            # Le titre APRÈS les documents : un dépôt renomme la demande
            # d'après son fichier (constaté sur un vrai compte).
            self._session.demander(
                "PUT", f"/signature_requests/{demande_id}/name",
                json={"name": demande.nom}, attendu=(200,),
            )

            acteurs: list[str] = []
            for rang, (nom, email) in enumerate(destinataires):
                prenom, patronyme = _prenom_nom(nom)
                acteur_id = self._session.demander(
                    "POST", f"/draft/{demande_id}/actors",
                    json={
                        "draftType": _TYPE_BROUILLON, "actorType": "signer",
                        "firstName": prenom, "lastName": patronyme,
                        "email": email, "locale": "fr",
                    },
                    attendu=(201,),
                ).json()["id"]
                for document, document_id, pages in deposes:
                    if email.lower() not in document.signataires:
                        continue
                    self._session.demander(
                        "POST", f"/draft/{demande_id}/signers/{acteur_id}/fields",
                        json={
                            "draftType": _TYPE_BROUILLON,
                            "actorIdentityType": "classic",
                            **CHAMP_SIGNATURE,
                            "page": pages,
                            "y": CHAMP_SIGNATURE["y"] - rang * (CHAMP_SIGNATURE["height"] + 10),
                            "documentId": document_id,
                        },
                        attendu=(201,),
                    )
                acteurs.append(acteur_id)

            # L'ORDRE DE SIGNATURE : le conseiller d'abord, puis chaque client
            # dans l'ordre de la liste, un par étape (l'ancien `ordered_signers`
            # de l'API v3). Circuit ordonné activé, puis l'acteur de rang i
            # déplacé de l'étape 0 vers l'étape i. Mesuré sur un vrai compte
            # jusqu'à deux clients (étapes : conseiller, client 1,
            # client 2). L'activation du circuit réordonne les acteurs ; seul
            # l'état final après les déplacements compte.
            if len(acteurs) > 1:
                self._session.demander(
                    "PUT", f"/draft/{demande_id}/actors/allow_custom_recipients_flow",
                    json={"draftType": _TYPE_BROUILLON, "allowCustomRecipientsFlow": True},
                    attendu=(200, 204),
                )
                for position, acteur_id in enumerate(acteurs[1:], start=1):
                    self._session.demander(
                        "PUT", f"/draft/{demande_id}/actors/{acteur_id}/move",
                        json={
                            "draftType": _TYPE_BROUILLON, "actorType": "signer",
                            "positionFrom": 0, "positionTo": position,
                        },
                        attendu=(200, 204),
                    )

            try:
                self._session.demander(
                    "POST", f"/signature_requests/{demande_id}/send", attendu=(200, 201, 204)
                )
            except PrestataireInjoignable as erreur:
                # Yousign injoignable AU RETOUR de l'envoi : la demande a pu
                # partir de son côté, supprimer le brouillon romprait alors
                # une enveloppe déjà envoyée. Seul ce dernier appel a cette
                # exception : plus tôt dans la préparation, rien n'a encore
                # été envoyé au signataire, le brouillon se retire sans risque.
                self._signaler(erreur)
                logger.warning(
                    "Enveloppe « %s » : Yousign injoignable au moment de l'envoi, "
                    "brouillon %s conservé par prudence.",
                    demande.nom, demande_id,
                )
                return None
        except (ErreurSignature, httpx.HTTPError, KeyError, ValueError, TypeError, ErreurApi, RuntimeError) as erreur:
            if demande_id:
                self._supprimer_brouillon(demande_id)
            self._signaler(erreur)
            logger.warning(
                "Enveloppe « %s » : envoi manuel, Yousign a refusé (%s) %s",
                demande.nom, type(erreur).__name__,
                getattr(erreur, "detail", "") or str(erreur)[:400],
            )
            return None
        return demande_id

    def _joindre(self, demande_id: str, nom_demande: str, nom_fichier: str, contenu: bytes) -> bool:
        """Une pièce jointe : déposée, puis marquée annexe (le champ
        à l'upload est refusé). Elle ne retient
        jamais la demande : un échec se trace, la pièce est retirée au mieux,
        et le retour (`False`) le dit à `envoyer`."""
        jointe_id = None
        try:
            jointe_id = self._session.demander(
                "POST", f"/signature_requests/{demande_id}/documents",
                fichiers={"file": (nom_fichier, contenu, "application/pdf")},
                attendu=(201,),
            ).json()["id"]
            self._session.demander(
                "POST", f"/signature_requests/{demande_id}/documents/{jointe_id}/set_attachment_mark",
                attendu=(200,),
            )
        except SessionExpiree:
            raise
        except (ErreurSignature, KeyError, ValueError) as erreur:
            logger.warning(
                "Enveloppe « %s » : pièce jointe %s refusée (%s), la demande part sans elle.",
                nom_demande, nom_fichier, type(erreur).__name__,
            )
            if jointe_id:
                try:
                    self._session.demander(
                        "DELETE", f"/signature_requests/{demande_id}/documents/{jointe_id}",
                        attendu=(200, 204, 404),
                    )
                except ErreurSignature:
                    logger.warning("Pièce jointe %s restée dans le brouillon %s.", jointe_id, demande_id)
            return False
        return True

    def annuler(self, reference: str) -> None:
        """Annule la demande chez Yousign, AU MIEUX : l'annulation chez nous
        est acquise avant, jamais d'exception."""
        try:
            self._session.demander(
                "POST", f"/signature_requests/{reference}/cancel",
                json={"reason": "contractualization_aborted"}, attendu=(200, 201, 204),
            )
        except ErreurSignature as erreur:
            self._signaler(erreur)
            logger.warning("Annulation de la demande %s refusée par Yousign (%s).", reference, type(erreur).__name__)

    def telecharger_documents_signes(self, reference: str) -> list[bytes] | None:
        """Les PDF signés, dans l'ordre du dépôt, sans les annexes ; `None`
        sur toute panne, jamais d'exception. L'API web rend UN
        fichier : le PDF seul, ou un zip dès deux documents."""
        try:
            listing = self._session.demander(
                "GET", f"/signature_requests/{reference}/documents", attendu=(200,)
            ).json()
            documents = listing.get("data", []) if isinstance(listing, dict) else listing
            noms = [str(d.get("name") or "").strip() for d in documents if not d.get("isAttachment") and d.get("name")]
            annexes = [str(d.get("name") or "").strip() for d in documents if d.get("isAttachment") and d.get("name")]
            reponse = self._session.demander(
                "GET", f"/signature_requests/{reference}/documents/download",
                attendu=(200,), binaire=True,
            )
            contenu = reponse.content
            if not contenu:
                return None
            if "zip" in reponse.headers.get("content-type", "") or contenu[:2] == b"PK":
                return [octets for _, octets in _eclater_le_paquet(contenu, noms, annexes, reference)] or None
            return [contenu]
        except (ErreurSignature, KeyError, ValueError, TypeError, AttributeError) as erreur:
            self._signaler(erreur)
            logger.warning("Demande %s : PDF signés non récupérés chez Yousign (%s).", reference, type(erreur).__name__)
            return None

    # --- Relecture de secours (relecture_signatures.py) : ces appels LÈVENT

    def statut(self, reference: str) -> str:
        """Le statut brut de la demande chez Yousign, en minuscules (`ongoing`,
        `done`, `declined`, `expired`, `canceled`, `deleted`...).
        LÈVE : l'appelant distingue une panne (429, 5xx, réseau) d'une demande
        inconnue (404). Un refus de connexion du compte le signale quand même."""
        corps = self._lire(f"/signature_requests/{reference}")
        if not isinstance(corps, dict):
            raise ErreurSignature("Réponse illisible du prestataire de signature.")
        return str(corps.get("status") or "").strip().lower()

    def signataires(self, reference: str) -> list[dict]:
        """Les destinataires de la demande, `{email, signe_le}` chacun, lus sur
        `GET .../recipients` en mode session (`signedAt` par destinataire,
        relevé sur un vrai compte). `signe_le` : instant
        du geste, `None` tant qu'il n'a pas signé. LÈVE comme `statut`.

        raccourci: le champ `email` d'un destinataire n'a pas été relevé sur un
        vrai compte (seul `signedAt` l'a été). Plafond : une adresse vide ici. Upgrade :
        relever la forme exacte sur le compte d'un cabinet."""
        corps = self._lire(f"/signature_requests/{reference}/recipients")
        # Liste nue, ou objet qui la porte sous `data` / `recipients`.
        if isinstance(corps, dict):
            corps = corps.get("data") or corps.get("recipients") or []
        if not isinstance(corps, list):
            raise ErreurSignature("Réponse illisible du prestataire de signature.")
        return [
            {
                "email": str(d.get("email") or "").strip().lower(),
                "signe_le": _instant_iso(d.get("signedAt")),
            }
            for d in corps
            if isinstance(d, dict)
        ]

    def _lire(self, chemin: str):
        """Un GET de relecture : le corps JSON, ou `ErreurSignature` (corps
        illisible compris). Un refus de connexion du compte est signalé."""
        try:
            reponse = self._session.demander("GET", chemin, attendu=(200,))
        except ErreurSignature as erreur:
            self._signaler(erreur)
            raise
        try:
            return reponse.json()
        except ValueError as erreur:
            raise ErreurSignature("Réponse illisible du prestataire de signature.") from erreur

    def _supprimer_brouillon(self, demande_id: str) -> None:
        try:
            self._session.demander(
                "DELETE", f"/signature_requests/{demande_id}", attendu=(200, 204, 404)
            )
        except ErreurSignature:
            logger.warning("Brouillon Yousign %s non supprimé.", demande_id)

    # --- Onboarding (services/compte_signature.py) : ces appels LÈVENT ----

    def lire_compte(self) -> dict:
        return self._session.demander("GET", "/me", attendu=(200,)).json()

    def lister_espaces(self) -> list[tuple[str, str]]:
        corps = self._session.demander("GET", "/workspaces", attendu=(200,)).json()
        espaces = corps.get("data", []) if isinstance(corps, dict) else corps
        return [(str(e["id"]), str(e.get("name") or e["id"])) for e in espaces]

    def webhooks_restants(self) -> int | None:
        """`None` : Yousign ne le dit pas, on n'arrête rien sur une inconnue."""
        corps = self._session.demander("GET", "/subscription", attendu=(200,)).json()
        restants = (corps.get("usage") or {}).get("remainingWebhooks")
        return restants if isinstance(restants, int) else None

    def creer_webhook(self, endpoint: str, workspace_id: str) -> tuple[str, str]:
        """Corps mesuré sur un vrai compte (201, `id` et `secretKey`).
        Yousign ne vérifie pas l'adresse à la création."""
        corps = self._session.demander(
            "POST", "/webhooks",
            json={
                "endpoint": endpoint,
                "description": DESCRIPTION_WEBHOOK,
                "subscribedEvents": list(EVENEMENTS_WEBHOOK),
                "scopes": ["*"],
                "autoRetry": True,
                "enabled": True,
                "workspaces": [workspace_id],
                "sandbox": False,
            },
            attendu=(200, 201),
        ).json()
        return str(corps["id"]), str(corps["secretKey"])

    def supprimer_webhook(self, webhook_id: str) -> None:
        self._session.demander("DELETE", f"/webhooks/{webhook_id}", attendu=(200, 204, 404))

    def webhook_existe(self, webhook_id: str) -> bool:
        corps = self._session.demander("GET", "/webhooks", attendu=(200,)).json()
        liste = corps.get("data", []) if isinstance(corps, dict) else corps
        return any(isinstance(w, dict) and w.get("id") == webhook_id for w in liste)
