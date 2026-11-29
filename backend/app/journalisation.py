"""Journalisation structurée du back : une ligne JSON par événement.

Deux sorties, même format JSON :
- stdout du conteneur (docker logs), comme un access log de proxy en JSON
  sur stdout ; rotation par le driver json-file plafonné ; remis à zéro à
  chaque recréation du conteneur.
- si LOGS_DIR est posé (volume nommé `logs` en prod) : fichier api.jsonl
  rotatif qui survit aux redéploiements. C'est la mémoire longue, docker logs la vue courante.

Jamais de donnée sensible dans un événement : ni jeton, ni mot de passe, ni
contenu patrimonial. Les champs sont techniques (méthode, chemin, statut,
durée, request_id) plus l'email de l'utilisateur de l'outil : un compte
interne, pas une donnée client.
"""

import asyncio
import json
import logging
import sys
import time
import uuid
from logging.handlers import TimedRotatingFileHandler, WatchedFileHandler
from pathlib import Path

import sqlalchemy as sa
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import ClientDisconnect, Request
from starlette.responses import Response

from app.config import reglages
from app.db import moteur

logger = logging.getLogger("crm")

# /health : bruit des healthchecks Docker.
_CHEMIN_SANTE = "/health"

# Routes publiques dont le chemin porte un jeton CLAIR : le portail de dépôt
# et le webhook Yousign par compte (un jeton par cabinet). Journalisé tel quel, le journal (stdout ET
# api.jsonl, la mémoire longue) deviendrait un stock de liens ouvrables : le
# clair ne se persiste nulle part, les logs compris. Le segment jeton est
# donc masqué ; la forme de la route suffit au diagnostic, request_id et
# statut font le reste.
_PREFIXE_DEPOT = "/api/v1/depot/"
_PREFIXE_WEBHOOK_SIGNATURE = "/api/v1/signature/webhook/"
_PREFIXES_A_JETON = (_PREFIXE_DEPOT, _PREFIXE_WEBHOOK_SIGNATURE)


def chemin_journalisable(chemin: str) -> str:
    for prefixe in _PREFIXES_A_JETON:
        if chemin.startswith(prefixe):
            _, separateur, reste = chemin[len(prefixe):].partition("/")
            return prefixe + "[jeton]" + (separateur + reste if separateur else "")
    return chemin


class FormateurJson(logging.Formatter):
    """Une ligne = un objet JSON. Les champs d'un événement structuré (extra
    `evenement`) sont fusionnés au premier niveau ; une exception part entière
    dans le champ `exception` (échappée, la ligne reste du JSON valide)."""

    def format(self, record: logging.LogRecord) -> str:
        ligne = {
            "horodatage": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "niveau": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        evenement = getattr(record, "evenement", None)
        if evenement:
            ligne.update(evenement)
        if record.exc_info:
            ligne["exception"] = self.formatException(record.exc_info)
        return json.dumps(ligne, ensure_ascii=False, default=str)


def configurer_journalisation() -> None:
    """Handler JSON unique sur le root logger, idempotent (--reload, ré-import
    par les tests). Les loggers d'uvicorn gardent leurs handlers propres :
    ses quelques lignes de démarrage restent en texte, assumé. Réservée au
    processus de l'API : il est le seul à tourner api.jsonl."""
    _configurer(_handler_fichier)


def configurer_journalisation_cron() -> None:
    """La même chose pour un cron (`python -m app.<module>`, `deploy/crontab`),
    à appeler en tête de son point d'entrée. Sans elle, le root logger reste
    à WARNING sans handler et les événements INFO du cron sont jetés.

    Les crons tournent DANS le conteneur de l'API (`docker compose exec`),
    avec le même LOGS_DIR : ils écrivent dans le même api.jsonl, mais sans
    jamais le tourner (`_handler_fichier_cron`).

    Le journal de chaque requête httpx (`HTTP Request: ...`, INFO) est
    coupé : la collecte de nuit en ferait des milliers de lignes par passage
    dans api.jsonl, sans rien que ses propres événements ne disent déjà."""
    _configurer(_handler_fichier_cron)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _configurer(handler_fichier) -> None:
    racine = logging.getLogger()
    if any(isinstance(h.formatter, FormateurJson) for h in racine.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(FormateurJson())
    racine.addHandler(handler)
    if reglages.logs_dir:
        racine.addHandler(handler_fichier(Path(reglages.logs_dir)))
    racine.setLevel(logging.INFO)


def _handler_fichier_cron(dossier: Path) -> logging.Handler:
    """api.jsonl en ajout, sans rotation : `WatchedFileHandler` rouvre le
    fichier quand l'API l'a tourné sous lui (inode changé).

    Un `TimedRotatingFileHandler` dans un cron (le cas d'
    `alerter_echeances_conformite` autrefois) arme sa première
    rotation sur la date de modification du fichier : lancé après minuit sur
    un api.jsonl écrit la veille, il le tourne dès sa première ligne. L'API,
    à sa ligne suivante, trouve la cible déjà là, rend la main sans réarmer
    (CPython 3.12) et écrit pour toujours dans l'archive du jour : la
    rétention meurt en silence (la condition « un seul processus » de
    `_handler_fichier`). L'API reste donc la seule à tourner le fichier."""
    dossier.mkdir(parents=True, exist_ok=True)
    handler = WatchedFileHandler(dossier / "api.jsonl", encoding="utf-8")
    handler.setFormatter(FormateurJson())
    return handler


def _handler_fichier(dossier: Path) -> logging.Handler:
    """Fichier JSON rotatif dans le volume de logs, une rotation par jour et
    180 archives quotidiennes (`api.jsonl.AAAA-MM-JJ`) : la durée de
    conservation RGPD retenue doit être portée par le gestionnaire lui-même.

    « 180 archives quotidiennes », pas « 180 jours calendaires » : shouldRollover
    (CPython 3.12) n'est évalué qu'à l'émission d'une ligne, donc un jour sans
    écriture ne produit aucune archive et une interruption de plusieurs jours
    n'en produit qu'une seule au retour, l'échéance sautant directement au
    minuit suivant. Tout arrêt cumulé repousse donc la ligne la plus ancienne
    au-delà de six mois, jamais en-deçà : le sens de l'écart compte pour la
    conformité, on conserve plus longtemps que décidé, pas moins.

    Condition de ce gestionnaire : un seul processus uvicorn (`backend/Dockerfile`,
    sans --workers). Dans doRollover (CPython 3.12), si le fichier cible de la
    rotation existe déjà, la méthode retourne avant de recalculer son échéance :
    un second processus qui perd la course au renommage ne réarme donc jamais
    la sienne, tente une rotation à chaque ligne, ne tourne plus jamais, et la
    rétention meurt en silence, sans la moindre erreur. Ajouter des workers
    casserait cette garantie.

    Une rotation par TAILLE (l'ancien calibre, 5 Mo x 3) ne garantit aucune
    durée : au débit mesuré en production, elle détruisait un segment bien
    avant 180 jours, rendant la purge par durée (script de purge du
    déploiement, RETENTION_JOURS=180) inopérante. Ce calibre est délibéré, ce
    n'est pas un oubli.

    RETENTION_JOURS=180 (script de purge) et backupCount=180 (ici)
    portent la même durée à deux endroits sur le même motif de fichiers, l'un
    par comptage, l'autre par ancienneté : la rétention effective est le
    MINIMUM des deux. Une dérive entre les deux valeurs ne peut donc que
    raccourcir l'historique, jamais l'allonger au-delà de la durée décidée.
    Un changement de durée touche les deux.

    Raccourci : une rotation purement temporelle ne borne plus la place occupée
    (boucle d'erreur, incident bavard). Au débit mesuré, le risque de saturation
    est faible mais réel. Évolution possible : surveiller la taille du volume, ou un gestionnaire
    combinant durée et taille maximale.
    """
    dossier.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(
        dossier / "api.jsonl",
        when="midnight",
        backupCount=180,
        encoding="utf-8",
        # UTC délibéré : la box et les tâches planifiées (cron) sont en UTC ;
        # une rotation à minuit local sur un serveur qui change d'heure
        # produirait des jours de 23 et 25 heures.
        utc=True,
    )
    handler.setFormatter(FormateurJson())
    return handler


def journaliser_evenement(type_evenement: str, **champs) -> None:
    logger.info(
        type_evenement, extra={"evenement": {"type": type_evenement, **champs}}
    )


def journaliser_demarrage() -> None:
    """Événement `api_demarrage` avec la révision Alembic effective : prouve le
    boot et le schéma en vigueur dans docker logs (les migrations elles-mêmes
    tournent dans le flux de déploiement, pas dans le conteneur)."""
    # Connexion synchrone au boot, bornée par le `connect_timeout` du moteur
    # (`db._connect_args`) : base injoignable = dix secondes de
    # retard et une révision nulle journalisée, pas un démarrage suspendu.
    try:
        with moteur.connect() as connexion:
            revision = connexion.execute(
                sa.text("SELECT version_num FROM alembic_version")
            ).scalar()
    except Exception:
        revision = None
        logger.exception("Révision Alembic illisible au démarrage.")
    journaliser_evenement("api_demarrage", revision_alembic=revision)


class JournalRequetesMiddleware(BaseHTTPMiddleware):
    """Un événement `requete_http` par requête : méthode, chemin, statut,
    durée, request_id, et selon le cas l'utilisateur résolu (posé par
    `utilisateur_courant`) ou le motif précis du 401 (posé par le
    gestionnaire `ErreurApi` de app/erreurs.py)."""

    async def dispatch(self, requete: Request, suite) -> Response:
        chemin = chemin_journalisable(requete.url.path)
        if chemin == _CHEMIN_SANTE:
            return await suite(requete)
        requete.state.request_id = uuid.uuid4().hex[:12]
        debut = time.monotonic()
        statut = 500
        try:
            reponse = await suite(requete)
            statut = reponse.status_code
            return reponse
        except (asyncio.CancelledError, ClientDisconnect):
            statut = 499  # convention nginx : client parti avant la réponse
            raise
        finally:
            champs = {
                "methode": requete.method,
                "chemin": chemin,
                "statut": statut,
                "duree_ms": round((time.monotonic() - debut) * 1000),
                "request_id": requete.state.request_id,
            }
            for cle in ("utilisateur", "motif_auth", "detail_auth", "cause_auth"):
                valeur = getattr(requete.state, cle, None)
                if valeur is not None:
                    champs[cle] = valeur
            journaliser_evenement("requete_http", **champs)
