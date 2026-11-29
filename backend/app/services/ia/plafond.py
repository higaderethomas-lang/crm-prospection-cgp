"""Le plafond du jour de l'IA : au-delà, les appels automatiques ne partent plus.

Chaque point d'envoi appelle `verifier()` AVANT d'envoyer : la somme des coûts
estimés depuis minuit (Paris, `journal.cout_du_jour`) contre
`reglages.ia_plafond_journalier_eur_ht` (0 l'éteint).

PAR CABINET : chaque cabinet a son plafond,
une boucle chez l'un ne coupe pas les autres. Le cabinet d'un appel
(`cabinet_courant`) : celui posé par le portail du client (`noter_cabinet`) ou
par `au_nom_du_cabinet` (à poser autour de toute future tâche planifiée qui
appellerait l'IA pour un cabinet ; le cron des alertes n'en appelle pas),
sinon le cabinet unique de l'utilisateur de la requête.
Sans cabinet sûr (utilisateur de plusieurs cabinets), l'appel compte au panier « hors cabinet », qui a le même plafond.

CE QUI PASSE QUAND MÊME : LE GESTE D'UN UTILISATEUR. Une écriture `/api/` d'un
utilisateur de l'application (un clic, un import, une analyse demandée ; jamais
un GET, `METHODES_SANS_GESTE`) n'est
jamais refusée pour un budget : elle passe et le journal le dit
(`au_dela_du_plafond`). Ne sont pas des gestes : les crons et le portail
public du client (`/api/v1/depot/`), qu'une boucle ou un tiers peut rejouer.

L'EXCEPTION EST UNE PANNE PASSAGÈRE pour chaque appelant : Mistral la rend en
`ErreurMistral` (503 rejouable), les étages de lecture retombent sur leur règle
comme sans réponse. Aucun chemin de plus à écrire.

Un compteur illisible ne coupe jamais le modèle.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from app.config import reglages
from app.services.ia import journal

log = logging.getLogger(__name__)

_GESTE: ContextVar[bool] = ContextVar("geste_humain", default=False)
_CABINET: ContextVar[uuid.UUID | None] = ContextVar("cabinet_de_l_appel", default=None)
# Posé par le middleware pour toute la requête, ÉCRIT par l'authentification :
# un dict mutable, parce qu'une dépendance synchrone tourne dans un fil qui
# reçoit une COPIE du contexte, et qu'une variable posée là s'y perdrait.
_REQUETE: ContextVar[dict | None] = ContextVar("requete_de_l_appel", default=None)

# Les routes publiques, montées sans compte (`app/main.py`) : portail du
# client, retour de Google, images de signature de mail, rappel de Yousign.
# Aucune n'est un geste.
PREFIXES_SANS_GESTE = (
    "/api/v1/auth/",
    "/api/v1/depot/",
    "/api/v1/oauth/google/",
    "/api/v1/images-signature/",
    "/api/v1/signature/webhook/",
)
# UNE LECTURE N'EST PAS UN GESTE : un écran qui se rafraîchit ou une requête rejouée
# par une boucle d'interface n'est pas un clic.
METHODES_SANS_GESTE = frozenset({"GET", "HEAD", "OPTIONS"})


class PlafondDuJourAtteint(RuntimeError):
    """Le coût estimé du jour a atteint le plafond : l'appel automatique ne part pas."""


def noter_utilisateur(utilisateur_id: uuid.UUID) -> None:
    """Par l'authentification : son cabinet se lira au premier appel payé."""
    requete = _REQUETE.get()
    if requete is not None:
        requete["utilisateur"] = utilisateur_id


def noter_cabinet(cabinet_id: uuid.UUID | None) -> None:
    """Par une route qui sait le cabinet (portail du client)."""
    requete = _REQUETE.get()
    if requete is not None:
        requete["cabinet"] = cabinet_id


@contextmanager
def au_nom_du_cabinet(cabinet_id: uuid.UUID | None) -> Iterator[None]:
    """Le temps du bloc, les appels comptent au plafond de ce cabinet."""
    jeton = _CABINET.set(cabinet_id)
    try:
        yield
    finally:
        _CABINET.reset(jeton)


def cabinet_courant() -> uuid.UUID | None:
    explicite = _CABINET.get()
    if explicite is not None:
        return explicite
    requete = _REQUETE.get()
    if requete is None:
        return None
    if "cabinet" not in requete and requete.get("utilisateur") is not None:
        requete["cabinet"] = _cabinet_unique(requete["utilisateur"])
    return requete.get("cabinet")


def utilisateur_courant() -> uuid.UUID | None:
    """L'utilisateur de la requête (noté par l'authentification) : le
    journal du coût se répartit par conseiller. Nul hors requête
    authentifiée (cron, portail public du client)."""
    requete = _REQUETE.get()
    return None if requete is None else requete.get("utilisateur")


def _cabinet_unique(utilisateur_id: uuid.UUID) -> uuid.UUID | None:
    import sqlalchemy as sa

    from app.db import Session
    from app.models.organisation import UtilisateurCabinet

    try:
        with Session() as session:
            cabinets = session.scalars(
                sa.select(UtilisateurCabinet.cabinet_id)
                .where(UtilisateurCabinet.utilisateur_id == utilisateur_id)
                .limit(2)
            ).all()
    except Exception:  # noqa: BLE001 - le compteur ne fait jamais tomber l'appel
        log.warning("cabinet de l'utilisateur illisible : appel hors cabinet", exc_info=True)
        return None
    return cabinets[0] if len(cabinets) == 1 else None


def verifier() -> bool:
    """Avant un envoi. Lève `PlafondDuJourAtteint` pour couper un appel
    automatique ; rend True quand un geste passe au-delà du plafond."""
    plafond = reglages.ia_plafond_journalier_eur_ht
    if plafond <= 0:
        return False
    try:
        cout = journal.cout_du_jour_estime(cabinet_courant())
    except Exception:  # noqa: BLE001 - le compteur ne fait jamais tomber l'appel
        log.warning("coût du jour de l'IA illisible : le plafond ne coupe pas", exc_info=True)
        return False
    if cout < plafond:
        return False
    if _GESTE.get():
        log.warning("plafond du jour de l'IA atteint (%.2f EUR HT) : un geste passe au-delà", cout)
        return True
    log.error("plafond du jour de l'IA atteint (%.2f EUR HT) : appel automatique coupé", cout)
    raise PlafondDuJourAtteint(f"plafond du jour de l'IA du cabinet atteint ({cout:.2f} EUR HT)")


def en_geste() -> bool:
    return _GESTE.get()


@contextmanager
def geste_humain() -> Iterator[None]:
    """Le temps du bloc, les appels sont ceux d'un geste : ils passent au-delà du plafond."""
    jeton = _GESTE.set(True)
    try:
        yield
    finally:
        _GESTE.reset(jeton)


class MarquerLeGeste:
    """Middleware ASGI : une écriture `/api/` hors du portail public est un
    geste (jamais GET, HEAD ni OPTIONS) ; toute requête `/api/` reçoit de quoi
    noter son cabinet."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, recevoir, envoyer) -> None:
        chemin = scope.get("path", "") if scope["type"] == "http" else ""
        if not chemin.startswith("/api/"):
            await self.app(scope, recevoir, envoyer)
            return
        jeton_requete = _REQUETE.set({})
        geste = (
            not chemin.startswith(PREFIXES_SANS_GESTE)
            and scope.get("method") not in METHODES_SANS_GESTE
        )
        jeton = _GESTE.set(True) if geste else None
        try:
            await self.app(scope, recevoir, envoyer)
        finally:
            if jeton is not None:
                _GESTE.reset(jeton)
            _REQUETE.reset(jeton_requete)
