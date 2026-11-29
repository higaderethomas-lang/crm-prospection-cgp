"""Connexion de la boîte Google d'un CGP (OAuth délégué, scope `gmail.send`).

Six routes, un seul but : obtenir puis conserver un refresh token qui
permette d'envoyer des e-mails DEPUIS la boîte du CGP, sans jamais détenir son
mot de passe. Le CGP part de l'application, autorise chez Google, et revient
ici.

DEUX PROPRIÉTÉS NON NÉGOCIABLES, aucune des deux n'est visible aux tests
naïfs :

1. **Le callback est PUBLIC.** Le navigateur y arrive depuis
   accounts.google.com, en navigation : il ne porte pas le header
   `Authorization: Bearer` qui authentifie tout le reste de l'API (app/auth.py).
   Exiger l'authentification ici rendrait la connexion impossible à terminer en
   production. Ce qui authentifie ce retour, c'est le `state` ET le cookie
   HttpOnly posé par `/demarrer` dans le même navigateur, dont le `state` est
   le défi PKCE : non devinables, émis par
   `/demarrer` sur une requête authentifiée. Même figure
   que le portail de dépôt, l'autre surface publique du repo,
   gardée par son jeton.
2. **Le state est à USAGE UNIQUE**, consommé dès qu'il est validé. S'il restait
   valable, quiconque en récupère la valeur (historique de navigateur, journal
   d'accès, en-tête Referer) pourrait faire écraser le jeton par le sien, et
   les mails partiraient de SA boîte.

Ces routes sont atteintes en NAVIGATION : le callback ne rend jamais d'erreur
JSON, il redirige toujours vers l'application avec un motif. Une enveloppe
`{"erreur": ...}` s'afficherait en pleine page chez l'utilisateur, et
exposerait des noms de variables d'environnement.

Identifiants de l'application (`GOOGLE_*`) : secrets de l'éditeur, pas du
CGP. Ils viennent du `.env` du serveur, jamais d'une saisie.
"""

import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from app.auth import UtilisateurDep
from app.config import reglages
from app.db import SessionDep
from app.erreurs import ErreurApi
from app.models.emails import CompteGoogle
from app.models.organisation import Utilisateur
from app.services import gmail_auth
from app.services.chiffrement import chiffrer, dechiffrer

# Les replis de ce module sont voulus (best-effort, retour « erreur » à
# l'écran) mais ne doivent pas être muets : une connexion Gmail refusée ne
# laisserait sinon que des codes HTTP.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/oauth/google")
router_public = APIRouter(prefix="/oauth/google")

# Le temps qu'un CGP franchisse l'écran de consentement Google, écran
# « application non vérifiée » compris. Large, mais borné : un state éternel
# est une clé qui traîne.
VALIDITE_STATE = timedelta(minutes=30)


def nom_cookie() -> str:
    """Le cookie qui lie la connexion en cours au navigateur qui l'a lancée.
    `__Host-` en https : ce préfixe interdit qu'un sous-domaine
    voisin le pose à notre place. En http local (redirect_uri
    http://localhost), le navigateur refuserait ce préfixe, qui exige Secure."""
    return "__Host-oauth_google" if _cookie_securise() else "oauth_google"


def _cookie_securise() -> bool:
    # Le cookie est relu au callback, sur l'hôte de la redirect_uri : c'est
    # son schéma qui décide, sans drapeau d'environnement de plus.
    return (reglages.google_redirect_uri or "").startswith("https://")


def _retour(motif: str) -> RedirectResponse:
    """Retour dans l'application avec le résultat en clair dans l'URL. Jamais
    de JSON : cette route est atteinte en navigation."""
    base = reglages.app_url_publique.rstrip("/")
    # La carte « Boîte d'envoi Gmail » vit sur la page Réglages :
    # le CGP revient là où il est parti.
    reponse = RedirectResponse(f"{base}/reglages?google={motif}")
    # Le vérificateur ne vaut que pour cette tentative, aboutie ou non.
    reponse.delete_cookie(
        nom_cookie(), path="/", secure=_cookie_securise(), httponly=True, samesite="lax"
    )
    return reponse


def _config() -> tuple[str, str, str]:
    """Les quatre identifiants (dont la clé de chiffrement), ou 503. Le
    message ne nomme aucune variable d'environnement : il peut finir sous les
    yeux d'un utilisateur."""
    if not (
        reglages.google_client_id
        and reglages.google_client_secret
        and reglages.google_redirect_uri
        and reglages.cle_chiffrement_secrets
    ):
        raise ErreurApi(
            "google_non_configure",
            "L'envoi d'e-mails depuis votre boîte n'est pas configuré sur "
            "cette installation.",
            503,
        )
    return (
        reglages.google_client_id,
        reglages.google_client_secret,
        reglages.google_redirect_uri,
    )


def _compte(session, utilisateur_id) -> CompteGoogle:
    """La ligne du CGP, créée à la volée si elle n'existe pas."""
    compte = session.get(CompteGoogle, utilisateur_id)
    if compte is None:
        compte = CompteGoogle(utilisateur_id=utilisateur_id)
        session.add(compte)
    return compte


@router.get("/statut")
def statut(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    compte = session.get(CompteGoogle, utilisateur.id)
    # Sans ce drapeau, le front montrait
    # « Connecter » sur une installation sans identifiants Google, et le
    # clic finissait en erreur rouge. Configurée = les 4 variables de
    # `_config` présentes ; le front masque le bouton sinon.
    configuree = bool(
        reglages.google_client_id
        and reglages.google_client_secret
        and reglages.google_redirect_uri
        and reglages.cle_chiffrement_secrets
    )
    return {
        "connectee": bool(compte and compte.refresh_token),
        "adresse": compte.adresse if compte else None,
        "configuree": configuree,
        # Connectée ET activée sont deux états distincts : le front
        # affiche le bouton d'activation entre les deux. Le contrat dit vrai
        # ssi connectée ET activée : sans le refresh_token, une date restée
        # posée (boîte révoquée par le cron avant le fix qui la remet à nul)
        # rendrait ce drapeau vrai pour une boîte non connectée.
        "envois_actifs": bool(compte and compte.refresh_token and compte.envois_actifs_depuis),
    }


@router.get("/demarrer")
def demarrer(response: Response, session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    """Rend l'URL d'autorisation ; c'est l'appelant qui y envoie le navigateur.

    Cette route REND l'URL au lieu de rediriger : elle est authentifiée, donc
    appelée en `fetch` avec le Bearer, et une redirection HTTP vers
    accounts.google.com depuis un `fetch` serait bloquée par le CORS.
    """
    client_id, _, redirect_uri = _config()
    compte = _compte(session, utilisateur.id)
    # Un state par utilisateur : deux CGP peuvent connecter leur boîte en même
    # temps sans se voler leur connexion en cours.
    # PKCE et lien au navigateur d'un même geste : le vérificateur
    # reste dans un cookie HttpOnly de CE navigateur, seul son défi S256 est
    # rangé et envoyé à Google, comme `state` et comme `code_challenge`. Un
    # autre navigateur qui recevrait l'URL n'a pas le vérificateur : son
    # retour est refusé au callback, avant tout échange.
    verificateur = secrets.token_urlsafe(64)
    compte.state = gmail_auth.defi_pkce(verificateur)
    compte.state_cree_le = datetime.now(timezone.utc)
    session.commit()
    response.set_cookie(
        nom_cookie(),
        verificateur,
        max_age=int(VALIDITE_STATE.total_seconds()),
        path="/",
        secure=_cookie_securise(),
        httponly=True,
        samesite="lax",
    )
    return {
        "url_autorisation": gmail_auth.construire_url_autorisation(
            client_id, redirect_uri, compte.state, compte.state
        )
    }


@router_public.get("/callback")
def callback(
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error or not code or not state:
        return _retour("refus" if error else "invalide")

    # Contrôlé AVANT toute consommation du state : si l'installation n'est
    # pas configurée, le CGP n'a encore rien perdu, il peut ressayer le
    # même lien.
    try:
        client_id, client_secret, redirect_uri = _config()
    except ErreurApi:
        return _retour("erreur")

    # Le retour doit venir du navigateur qui a lancé la connexion. Testé
    # AVANT la base : un retour étranger ne consomme pas le state du CGP.
    # Comparaison en octets : `compare_digest` lève sur une chaîne non ASCII,
    # et `state` vient de l'URL.
    verificateur = request.cookies.get(nom_cookie())
    if not verificateur or not hmac.compare_digest(
        gmail_auth.defi_pkce(verificateur).encode(), state.encode()
    ):
        return _retour("invalide")

    compte = session.query(CompteGoogle).filter_by(state=state).one_or_none()
    if compte is None or compte.state_cree_le is None:
        return _retour("invalide")
    if datetime.now(timezone.utc) - compte.state_cree_le > VALIDITE_STATE:
        return _retour("invalide")

    # Consommé AVANT tout appel sortant : le state ne vaut qu'une fois, qu'il
    # aboutisse ou non.
    compte.state = None
    compte.state_cree_le = None
    # Committe et pas flush : le state ne vaut qu'une fois, meme si la suite
    # tombe. Un flush serait annule par le rollback de fin de requete et le
    # rendrait a nouveau valable.
    session.commit()

    try:
        jetons = gmail_auth.echanger_code(
            client_id, client_secret, code, redirect_uri, verificateur
        )
        # L'adresse n'est pas décorative : la boîte branchée doit être
        # celle du compte qui l'a demandée. Illisible = refus, comme une
        # adresse différente : on ne range pas un jeton qu'on ne sait pas
        # attribuer.
        adresse = gmail_auth.adresse_du_compte(jetons["access_token"]).strip()
        utilisateur = session.get(Utilisateur, compte.utilisateur_id)
        if not adresse:
            return _retour("erreur")
        if adresse.lower() != utilisateur.email.strip().lower():
            try:
                gmail_auth.revoquer_jeton(jetons["refresh_token"])
            except Exception:
                # best-effort, comme à la déconnexion
                logger.exception("Gmail : révocation du jeton refusé impossible")
            return _retour("autre_adresse")
        compte.refresh_token = chiffrer(jetons["refresh_token"])
        compte.adresse = adresse
    except Exception:
        logger.exception("Gmail : échec de la connexion de la boîte (retour « erreur »)")
        return _retour("erreur")

    compte.connecte_le = datetime.now(timezone.utc)
    compte.rafraichi_le = compte.connecte_le
    # Connecter n'active jamais les envois, y compris une reconnexion après
    # révocation (le cron efface refresh_token sur invalid_grant sans toucher
    # cette date) : sinon l'ancienne date d'activation relâcherait tout
    # l'arriéré accumulé depuis.
    compte.envois_actifs_depuis = None
    session.commit()
    return _retour("ok")


@router.delete("/", status_code=204)
def deconnecter(session: SessionDep, utilisateur: UtilisateurDep) -> None:
    """Déconnexion de la boîte : révocation BEST-EFFORT chez
    Google (le CGP peut aussi révoquer depuis son compte Google ; un échec
    réseau ne doit pas l'empêcher de retirer sa boîte de l'application),
    puis oubli local du jeton et de l'adresse. Idempotent : 204 même sans
    boîte connectée."""
    compte = session.get(CompteGoogle, utilisateur.id)
    if compte is None or compte.refresh_token is None:
        return
    try:
        gmail_auth.revoquer_jeton(dechiffrer(compte.refresh_token))
    except Exception:
        # Best-effort : la révocation distante peut échouer (réseau, jeton
        # déjà révoqué), l'oubli local prime.
        logger.exception("Gmail : révocation du jeton à la déconnexion impossible")
    compte.refresh_token = None
    compte.adresse = None
    compte.connecte_le = None
    compte.rafraichi_le = None
    # Sinon une reconnexion réactiverait les envois en silence, et l'ancienne
    # date laisserait repartir tout l'arriéré accumulé entre les deux.
    compte.envois_actifs_depuis = None
    session.commit()


@router.post("/envois", status_code=204)
def activer_envois(session: SessionDep, utilisateur: UtilisateurDep) -> None:
    """Active les envois depuis la boîte du CGP.

    Second geste, distinct de la connexion : brancher une boîte n'envoie
    rien tant que ceci n'a pas été fait. L'instant est TOUJOURS le présent,
    jamais une date passée : c'est lui qui fait la frontière entre les mails
    qui partiront et l'arriéré qui restera en attente.
    """
    compte = session.get(CompteGoogle, utilisateur.id)
    if compte is None or not compte.refresh_token:
        raise ErreurApi(
            "google_non_connectee",
            "Connectez d'abord votre boîte Google.",
            409,
        )
    compte.envois_actifs_depuis = datetime.now(timezone.utc)
    session.commit()


@router.delete("/envois", status_code=204)
def couper_envois(session: SessionDep, utilisateur: UtilisateurDep) -> None:
    """Coupe les envois sans déconnecter la boîte.

    Les mails continuent de se programmer, aucun ne part. Idempotent : 204
    même si les envois étaient déjà coupés.
    """
    compte = session.get(CompteGoogle, utilisateur.id)
    if compte is None:
        return
    compte.envois_actifs_depuis = None
    session.commit()
