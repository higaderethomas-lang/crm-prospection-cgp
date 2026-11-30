"""Assemblage de l'API : gestionnaires d'erreur, CORS, montage des routeurs.

Fichier fermé : les endpoints s'ajoutent dans `app/routers/`, jamais ici.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, suppress

import sqlalchemy as sa
from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.requests import ClientDisconnect

from app.admission import AdmissionRequetes
from app.services.ia.plafond import MarquerLeGeste
from app.auth import utilisateur_courant
from app.controle_configuration import journaliser_anomalies_configuration, sante
from app.debit import compter_debit
from app.memoire_api import boucle_horaire
from app.config import reglages as configuration
from app.db import moteur
from app.erreurs import ErreurApi, enregistrer_gestionnaires_erreur, reponse_erreur_interne
from app.journalisation import (
    JournalRequetesMiddleware,
    chemin_journalisable,
    configurer_journalisation,
    journaliser_demarrage,
)
from app.routers import (
    adresses,
    agenda,
    analyse_rdv,
    assureurs,
    auth,
    cabinet,
    conformite_cabinet,
    compte_signature,
    conformite_etapes,
    criblage,
    depot,
    enveloppes_signature,
    fiche_patrimoniale,
    fiche_personne,
    journal,
    lcbft,
    leads,
    mails,
    mot_de_passe,
    notifications,
    oauth_google,
    photos,
    potentiels,
    prospects,
    recherche,
    referentiels,
    reglages,
    reglementaire,
    relance_apres_rdv,
    relance_proposee,
    signature,
    signatures,
    suivi_signatures,
)

configurer_journalisation()


@asynccontextmanager
async def _cycle_de_vie(app: FastAPI):
    journaliser_demarrage()
    # Les replis de configuration qui vont dans le mauvais sens se disent ici,
    # au boot, et jamais plus tard : muets, ils passeraient inaperçus. Ne bloque
    # pas le démarrage, par choix assumé : voir la tête de
    # `app/controle_configuration.py`.
    journaliser_anomalies_configuration()
    # Mesure horaire de la mémoire, puis `malloc_trim` (`app/memoire_api.py`). Ne
    # lève jamais.
    memoire = asyncio.create_task(boucle_horaire())
    yield
    memoire.cancel()
    with suppress(asyncio.CancelledError):
        await memoire


# Schéma et pages de doc non servis : `app.openapi()` reste lisible en test.
app = FastAPI(
    title="CRM Prospection",
    lifespan=_cycle_de_vie,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

enregistrer_gestionnaires_erreur(app)


# Message unique du refus : il dit au conseiller quoi nettoyer. L'octet nul
# arrive tout seul d'un copier-coller depuis un PDF ou d'un export d'assureur
# mal encodé, et « Erreur interne du serveur » ne lui apprenait rien.
MESSAGE_VALEUR_INTRANSMISSIBLE = (
    "Une valeur du corps contient un caractère que la base ne peut pas "
    "stocker (octet nul, souvent un copier-coller depuis un PDF). "
    "Retapez le champ concerné."
)

# Caractère du corps qui n'a pas de représentation dans l'encodage de la base
# (SQLSTATE 22P05, `untranslatable_character`) : c'est le même octet nul, vu
# depuis une colonne JSON, où psycopg laisse Postgres trancher. Seule valeur
# de SQLSTATE reconnue ici, et pour la même raison que l'absence de SQLSTATE :
# elle ne peut venir que de ce qu'on nous a envoyé.
SQLSTATE_CARACTERE_INTRADUISIBLE = "22P05"


@app.exception_handler(DataError)
async def _valeur_intransmissible(requete: Request, exc: DataError) -> Response:
    """422 et non 500 quand une valeur du corps n'est pas stockable telle
    quelle.

    **Portée : toute l'API, écrans du CRM compris.** Aucun appel qui réussit
    aujourd'hui ne change de réponse ; seules les routes d'écriture qui
    rendaient 500 sur un octet nul rendent désormais 422 `champs_invalides`.

    **Le SQLSTATE est le discriminant, et il est net.** Absent : psycopg a
    refusé la valeur AVANT de l'envoyer (« PostgreSQL text fields cannot
    contain NUL (0x00) bytes ») - c'est le corps. `22P05` : Postgres a répondu,
    mais pour dire qu'un caractère du corps n'est pas convertible (`\\u0000`
    dans une colonne JSON) - c'est encore le corps. Tout autre SQLSTATE veut
    dire que notre requête est fautive (division par zéro, cast impossible) :
    ça reste un 500 journalisé avec sa trace, l'exception est relevée et le
    middleware ci-dessous la rattrape.

    Le champ fautif n'est pas nommé : l'erreur de la base ne le porte pas.
    **Les alias de chaîne partagés le nomment en amont**
    (`schemas/texte.SansOctetNul` sur `Isin`, `Nom500`, `Texte200` et les
    `TexteNonVide` des périmètres) : pydantic répond avec le chemin du champ, et
    ce filet-ci ne sert plus que les textes qui voyagent dans une structure JSON
    libre, sans champ déclaré.
    """
    sqlstate = getattr(exc.orig, "sqlstate", None)
    if sqlstate is not None and sqlstate != SQLSTATE_CARACTERE_INTRADUISIBLE:
        raise exc
    # Une seule écriture du format d'erreur : le gestionnaire d'`ErreurApi` déjà
    # enregistré, réutilisé plutôt que recopié.
    return await app.exception_handlers[ErreurApi](
        requete,
        ErreurApi("champs_invalides", MESSAGE_VALEUR_INTRANSMISSIBLE, 422),
    )


# Ajouté avant le CORS, donc exécuté à l'intérieur de lui : le 500 d'une
# exception inattendue traverse le CORSMiddleware et porte ses en-têtes. Sans
# ça, la réponse est rendue par ServerErrorMiddleware, en amont du CORS, et le
# navigateur masque au front l'erreur de l'API.
@app.middleware("http")
async def _erreur_interne_avec_cors(
    requete: Request, suite: Callable[[Request], Awaitable[Response]]
) -> Response:
    try:
        return await suite(requete)
    except ClientDisconnect:
        # Client parti avant la réponse : pas une erreur serveur. Laisser
        # remonter au JournalRequetesMiddleware qui journalise un 499.
        raise
    except Exception:
        # L'exception n'atteint plus ServerErrorMiddleware : la trace est
        # journalisée ici, sinon elle est perdue.
        request_id = getattr(requete.state, "request_id", None)
        # Chemin masqué comme au JournalRequetesMiddleware : celui des routes
        # publiques du portail porte le jeton clair.
        chemin = chemin_journalisable(requete.url.path)
        logging.getLogger(__name__).exception(
            "erreur_interne %s %s [request_id=%s]",
            requete.method,
            chemin,
            request_id,
            extra={
                "evenement": {
                    "type": "erreur_interne",
                    "request_id": request_id,
                    "methode": requete.method,
                    "chemin": chemin,
                }
            },
        )
        return reponse_erreur_interne(request_id, requete)


# Sous le journal : la durée journalisée d'une requête compte son attente à
# l'admission, une file qui se forme se lit donc dans les logs
# (`app/admission.py`).
app.add_middleware(AdmissionRequetes)

# Une requête `/api/` d'un utilisateur est un geste : ses appels à l'IA passent
# au-delà du plafond du jour ; le portail public et les crons, non
# (`app/services/ia/plafond.py`).
app.add_middleware(MarquerLeGeste)

# Ajouté après le middleware de 500 et avant le CORS : le journal voit le
# statut final (500 déjà converti en réponse) et pose request_id avant lui ;
# les préflights OPTIONS, court-circuités par le CORS externe, ne sont pas
# journalisés.
app.add_middleware(JournalRequetesMiddleware)


# Front Vite en développement (port 5183 par défaut, `CORS_ORIGINES`).
app.add_middleware(
    CORSMiddleware,
    allow_origins=configuration.cors_origines,
    # Le cookie qui lie la connexion Google au navigateur vient d'un fetch du
    # front sur un autre port : sans credentials, le navigateur l'ignore. Sans
    # risque ici : les origines sont une liste explicite de postes de dev.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Le front lit le nom du fichier dans `Content-Disposition` pour le poser
    # dans les téléchargements (`lib/telechargement.ts`). Sans cette ligne, le
    # navigateur le masque au JavaScript - la requête réussit, le header est là,
    # et `reponse.headers.get(...)` rend `null` : tous les documents finissent
    # nommés par leur repli (« document.pdf »).
    expose_headers=["Content-Disposition"],
)


@app.get("/health")
def health() -> dict[str, str]:
    """Sonde de vie publique (Caddy la proxifie) : un corps constant, sans
    lecture de base ni de configuration. Le smoke de `deploy.sh`, `heartbeat.sh`
    et le healthcheck du compose ne lisent que le code 200. Le détail vit sur
    `/health/detail`."""
    return {"statut": "ok"}


@app.get("/health/detail")
def health_detail(requete: Request) -> dict[str, object]:
    """Les anomalies de configuration et d'exploitation, pour un humain sur la
    box : `docker compose exec -T api python -c "import urllib.request;
    print(urllib.request.urlopen('http://localhost:8000/health/detail',
    timeout=5).read().decode())"`. Caddy ne la proxifie pas (`handle /health` est
    exact) ; refusée hors boucle locale en plus."""
    if requete.client is None or requete.client.host not in ("127.0.0.1", "::1"):
        raise ErreurApi("introuvable", "Ressource introuvable.", 404)
    return sante()


@app.get("/health/base")
def health_base(requete: Request) -> Response:
    """Sonde de la base pour le smoke de `deploy.sh` et `heartbeat.sh` toutes les
    cinq minutes : un `select 1` par le moteur de l'application, 200 si la base
    répond, 503 sinon. `/health` ne lit pas la base et le doit (healthcheck du
    compose) : sans cette sonde, un déploiement sur une base injoignable passerait
    le smoke au vert. Boucle locale seulement, comme `/health/detail`."""
    if requete.client is None or requete.client.host not in ("127.0.0.1", "::1"):
        raise ErreurApi("introuvable", "Ressource introuvable.", 404)
    try:
        with moteur.connect() as connexion:
            connexion.execute(sa.text("select 1"))
    except Exception:
        logging.getLogger(__name__).exception("Sonde de base : base injoignable")
        return JSONResponse({"statut": "base_injoignable"}, status_code=503)
    return JSONResponse({"statut": "ok"})


# Authentification exigée sur tout `/api/v1` : posée une fois ici, aucun routeur
# n'a à y penser. Un endpoint qui a besoin de l'utilisateur le redemande par
# `UtilisateurDep`, FastAPI ne le résout qu'une fois. Le débit par compte passe
# juste après (`app/debit.py`) : un jeton refusé ne compte pas.
AUTHENTIFIE = [Depends(utilisateur_courant), Depends(compter_debit)]

# Route publique de connexion : elle émet le jeton que toutes les autres
# exigent (app/routers/auth.py).
app.include_router(auth.router_public, prefix="/api/v1", tags=["auth"])

# Autre exception : le portail public de dépôt, monté SANS la dépendance
# d'authentification. Pas ouvert pour autant : ses routes sont gardées par un
# jeton non devinable à durée bornée (app/services/lien_depot.py) et par un rate
# limiting.
app.include_router(depot.router_public, prefix="/api/v1", tags=["depot"])

# Deuxième route publique : le retour de Google après autorisation d'une boîte
# (app/routers/oauth_google.py). Le navigateur y arrive depuis
# accounts.google.com, sans le header d'authentification ; elle est gardée par
# le state OAuth, à usage unique.
app.include_router(oauth_google.router_public, prefix="/api/v1", tags=["oauth-google"])

# Troisième route publique : l'image d'une signature de mail. Un client mail ne
# s'authentifie pas ; elle est gardée par l'identifiant non devinable de l'image
# (UUID v4) et ne sert qu'un type déduit des octets.
app.include_router(signatures.router_public, prefix="/api/v1", tags=["signatures"])

# Quatrième route publique : le rappel du prestataire de signature électronique
# (app/routers/signature.py). Yousign n'a pas de compte chez nous et ne peut pas
# s'authentifier ; elle est gardée par la signature HMAC de l'abonnement, et
# refuse tout hors bac à sable tant que le secret n'est pas posé.
app.include_router(signature.router_public, prefix="/api/v1", tags=["signature"])

for routeur, etiquette in (
    (leads.router, "leads"),
    (prospects.router, "prospects"),
    (potentiels.router, "potentiels"),
    (conformite_etapes.router, "conformite-etapes"),
    (enveloppes_signature.router, "enveloppes-signature"),
    (fiche_patrimoniale.router, "fiche-patrimoniale"),
    (fiche_personne.router, "fiche-personne"),
    (reglementaire.router, "reglementaire"),
    (referentiels.router, "referentiels"),
    (mot_de_passe.router, "mot-de-passe"),
    (reglages.router, "reglages"),
    (compte_signature.router, "compte-signature"),
    (photos.router, "photos"),
    (journal.router, "journal"),
    (recherche.router, "recherche"),
    (mails.router, "mails"),
    (agenda.router, "agenda"),
    (depot.router, "lien-depot"),
    (relance_proposee.router, "relance-proposee"),
    (relance_apres_rdv.router, "relance-apres-rdv"),
    (criblage.router, "criblage"),
    (lcbft.router, "lcbft"),
    (signatures.router, "signatures"),
    (suivi_signatures.router, "suivi-signatures"),
    (oauth_google.router, "oauth-google"),
    (adresses.router, "adresses"),
    (cabinet.router, "cabinet"),
    (conformite_cabinet.router, "conformite-cabinet"),
    (assureurs.router, "assureurs"),
    (notifications.router, "notifications"),
    (analyse_rdv.router, "analyse-rdv"),
):
    app.include_router(
        routeur, prefix="/api/v1", tags=[etiquette], dependencies=AUTHENTIFIE
    )
