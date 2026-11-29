"""Le compte Yousign du cabinet.

Un compte par cabinet, partagé par ses CGP. Seul le titulaire
(rattachement `titulaire`, `auth.est_titulaire`) le pose, le teste ou le retire ; tout membre en
lit l'état. Le cabinet est celui de `mentions_legales.cabinet_de`, le même
que celui qui expédie les demandes.

L'ONBOARDING EST AUTONOME : le titulaire saisit l'e-mail et le mot de passe
de son compte web Yousign, le reste est fait ici (connexion, espace de
travail, quota, webhook créé par le code). RIEN N'EST STOCKÉ SI UN PAS
ÉCHOUE, et chaque échec a son code et sa phrase (`MESSAGES`).
"""

import json
import logging
import secrets
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app import auth
from app.config import reglages
from app.erreurs import ErreurApi
from app.models.compte_signature import CompteSignature
from app.models.organisation import Cabinet, Utilisateur
from app.services import chiffrement, mentions_legales, signature_yousign
from app.services.personnes import nom_affichage_py
from app.services.signature_yousign import ServiceYousign
from app.services.yousign_session import (
    CompteSansMotDePasse,
    DoubleAuthentification,
    ErreurSignature,
    PrestataireInjoignable,
    SessionExpiree,
    TropDeTentatives,
    _journalisable,
)

logger = logging.getLogger("crm.signature")

# Les refus de Yousign, traduits en code et phrase de l'écran.
MESSAGES: dict[str, tuple[int, str]] = {
    "identifiants_refuses": (
        422,
        "Youtrust (Yousign) refuse cet e-mail ou ce mot de passe. Vérifiez-les en vous "
        "connectant sur yousign.app. Si vous vous connectez à Youtrust avec "
        "Google, définissez d'abord un mot de passe (« Mot de passe oublié » "
        "sur yousign.app).",
    ),
    "compte_google": (
        422,
        "Ce compte Youtrust (Yousign) se connecte avec Google, sans mot de passe. "
        "Définissez un mot de passe sur yousign.app (« Mot de passe oublié »), "
        "puis saisissez-le ici.",
    ),
    "double_authentification": (
        422,
        "La double authentification est active sur ce compte Youtrust (Yousign) : "
        "L'application ne peut pas s'y connecter seule. Désactivez-la dans les "
        "paramètres de sécurité de votre compte Youtrust, puis réessayez.",
    ),
    "droits_insuffisants": (
        422,
        "Ce compte Youtrust (Yousign) n'a pas les droits nécessaires pour créer la "
        "notification de signature (webhook). Utilisez le compte "
        "administrateur de l'organisation Youtrust du cabinet.",
    ),
    "trop_de_tentatives": (
        429,
        "Youtrust (Yousign) bloque temporairement les connexions de ce compte après "
        "trop de tentatives. Réessayez dans quelques minutes.",
    ),
    "yousign_injoignable": (503, "Youtrust (Yousign) ne répond pas. Réessayez dans quelques minutes."),
    "yousign_refus": (
        502,
        "Youtrust (Yousign) a refusé l'opération. Réessayez ; si le refus persiste, "
        "contactez l'administrateur de l'application.",
    ),
}
MESSAGE_COMPTE_ABSENT = (
    "La signature électronique n'est pas configurée pour votre cabinet : le "
    "titulaire doit enregistrer le compte Youtrust (Yousign) du cabinet dans Réglages."
)
MESSAGE_WEBHOOK_PERDU = "La notification de signature n'existe plus chez Youtrust (Yousign) : le titulaire doit réenregistrer les accès dans Réglages."
MESSAGE_ESPACE_PERDU = "L'espace de travail enregistré n'existe plus dans Youtrust (Yousign) : le titulaire doit réenregistrer les accès dans Réglages."
MESSAGE_ILLISIBLE = "Les accès enregistrés sont illisibles : le titulaire doit les ressaisir dans Réglages."


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _fermer_session(service: ServiceYousign) -> None:
    """Ferme le transport httpx sous-jacent. Personne ne le fait ailleurs
    aujourd'hui ; nos opérations, elles, ouvrent une session par appel
    et doivent la rendre (`ServiceYousign` porte toujours une
    `SessionYoutrust`, qui expose `fermer()`)."""
    service._session.fermer()


def _mfa_active(mfa_factors) -> bool:
    """Forme observée : dict {type: {active, enrolled, default}} ; seul `active` compte."""
    if isinstance(mfa_factors, dict):
        facteurs = mfa_factors.values()
    else:
        return False
    return any(isinstance(facteur, dict) and bool(facteur.get("active")) for facteur in facteurs)


def _traduire(erreur: ErreurSignature) -> ErreurApi:
    """Le refus de Yousign en code et phrase de l'écran."""
    if isinstance(erreur, CompteSansMotDePasse):
        code = "compte_google"
    elif isinstance(erreur, DoubleAuthentification):
        code = "double_authentification"
    elif isinstance(erreur, SessionExpiree):
        code = "identifiants_refuses"
    elif isinstance(erreur, TropDeTentatives):
        code = "trop_de_tentatives"
    elif isinstance(erreur, PrestataireInjoignable) or (erreur.statut or 0) >= 500:
        code = "yousign_injoignable"
    elif erreur.statut == 403:
        code = "droits_insuffisants"
    else:
        code = "yousign_refus"
    statut, message = MESSAGES[code]
    if code == "yousign_refus" and (motif := _motif_du_refus(erreur.detail)):
        message = f"{message} (motif : {motif})"
    return ErreurApi(code, message, statut)


def _motif_du_refus(detail: str) -> str | None:
    """Le motif que Yousign donne d'un refus non nommé : une phrase fixe le
    cacherait, et le titulaire ne pourrait rien corriger. Lu dans le
    corps JSON que `detail` porte après le statut (`POST /x -> 400 {...}`) :
    `violations[].message`, sinon `detail`. Repassé par le masque des
    secrets du journal et borné : c'est un indice, pas une trace."""
    _, _, reste = detail.partition(" -> ")
    _, _, corps = reste.partition(" ")
    try:
        lu = json.loads(corps)
    except ValueError:
        return None
    if not isinstance(lu, dict):
        return None
    violations = lu.get("violations")
    if isinstance(violations, list):
        textes = [v.get("message") for v in violations if isinstance(v, dict)]
        motif = " ; ".join(t for t in textes if isinstance(t, str) and t.strip())
    else:
        motif = lu.get("detail") if isinstance(lu.get("detail"), str) else ""
    motif = _journalisable(motif.strip())
    if not motif:
        return None
    return motif if len(motif) <= 160 else motif[:159] + "…"


def cabinet_du(session: SessionSql, utilisateur: Utilisateur) -> Cabinet:
    cabinet = mentions_legales.cabinet_de(session, utilisateur)
    if cabinet is None:
        raise ErreurApi("aucun_cabinet", "Vous n'êtes rattaché à aucun cabinet : le compte Youtrust (Yousign) se règle par cabinet.", 409)
    return cabinet


def exiger_titulaire(session: SessionSql, cabinet: Cabinet, utilisateur: Utilisateur) -> None:
    if not auth.est_titulaire(session, utilisateur.id, cabinet.id):
        raise ErreurApi("acces_interdit", "Seul le titulaire du cabinet peut modifier le compte Youtrust (Yousign).", 403)


def compte_du_cabinet(session: SessionSql, cabinet_id: uuid.UUID) -> CompteSignature | None:
    return session.execute(
        sa.select(CompteSignature).where(CompteSignature.cabinet_id == cabinet_id)
    ).scalar_one_or_none()


def compte_par_jeton(session: SessionSql, jeton: str) -> CompteSignature | None:
    return session.execute(
        sa.select(CompteSignature).where(CompteSignature.jeton_webhook == jeton)
    ).scalar_one_or_none()


def _lire(valeur: bytes | None) -> str | None:
    if valeur is None:
        return None
    try:
        return chiffrement.dechiffrer(valeur)
    except (chiffrement.CleChiffrementAbsente, ValueError):
        return None


def secret_du_webhook(compte: CompteSignature) -> str | None:
    return _lire(compte.webhook_secret_chiffre)


def url_webhook(jeton: str) -> str:
    return f"{reglages.app_url_publique.rstrip('/')}/api/v1/signature/webhook/{jeton}"


def _email_masque(email: str) -> str:
    local, _, domaine = email.partition("@")
    return f"{local[:1]}***@{domaine}" if domaine else "***"


def etat(session: SessionSql, utilisateur: Utilisateur) -> dict:
    """Ce que l'écran Réglages montre : jamais le mot de passe, ni le
    secret, ni le jeton, ni l'e-mail en clair."""
    cabinet = cabinet_du(session, utilisateur)
    vide = {
        "configure": False,
        "modifiable": auth.est_titulaire(session, utilisateur.id, cabinet.id),
        "email_masque": None, "espace": None, "etat": None, "message": None,
        "dernier_controle_le": None, "consentement_le": None, "consentement_par": None,
        # Le cabinet dont c'est le compte : un conseiller rattaché à
        # plusieurs cabinets ne savait pas lequel il réglait.
        "cabinet_nom": cabinet.nom,
    }
    compte = compte_du_cabinet(session, cabinet.id)
    if compte is None:
        return vide
    email = _lire(compte.email_chiffre)
    auteur = session.get(Utilisateur, compte.consentement_par) if compte.consentement_par else None
    return {
        **vide,
        "configure": True,
        "email_masque": _email_masque(email) if email else None,
        "espace": {"id": compte.workspace_id, "nom": compte.workspace_nom},
        "etat": compte.etat,
        "message": compte.message,
        "dernier_controle_le": compte.dernier_controle_le,
        "consentement_le": compte.consentement_le,
        "consentement_par": nom_affichage_py(auteur.prenom, auteur.nom) if auteur else None,
    }


def _choisir_espace(espaces: list[tuple[str, str]], workspace_id: str | None) -> tuple[str, str]:
    liste = {"espaces": [{"id": i, "nom": n} for i, n in espaces]}
    if not espaces:
        raise ErreurApi("aucun_espace", "Le compte Youtrust (Yousign) ne contient aucun espace de travail. Créez-en un dans Youtrust, puis réessayez.", 422)
    if workspace_id:
        for identifiant, nom in espaces:
            if identifiant == workspace_id:
                return identifiant, nom
        raise ErreurApi("espace_inconnu", "Cet espace de travail n'existe pas dans le compte Youtrust (Yousign).", 422, liste)
    if len(espaces) > 1:
        raise ErreurApi(
            "espace_a_choisir",
            "Le compte Youtrust (Yousign) contient plusieurs espaces de travail : choisissez celui où partiront les demandes de signature.",
            409, liste,
        )
    return espaces[0]


def enregistrer(
    session: SessionSql,
    utilisateur: Utilisateur,
    *,
    email: str,
    mot_de_passe: str,
    workspace_id: str | None,
    consentement: bool,
) -> dict:
    """Connexion, compte (/me), espace, quota, ancien webhook retiré,
    nouveau webhook créé, stockage chiffré : dans cet ordre, et rien n'est
    écrit tant que tout n'a pas réussi. Seule exception, dite : si NOTRE
    ancien webhook a été retiré et que la suite échoue, la ligne existante
    perd son webhook et passe « à reconnecter » (sinon elle mentirait)."""
    cabinet = cabinet_du(session, utilisateur)
    exiger_titulaire(session, cabinet, utilisateur)
    email = email.strip()
    if not email or not mot_de_passe:
        raise ErreurApi("champs_invalides", "L'e-mail et le mot de passe Youtrust (Yousign) sont requis.", 422)
    if not consentement:
        raise ErreurApi("consentement_requis", "Cochez l'autorisation donnée à l'application d'agir avec ce compte Youtrust (Yousign).", 422)
    try:
        email_chiffre = chiffrement.chiffrer(email)
        mot_de_passe_chiffre = chiffrement.chiffrer(mot_de_passe)
    except chiffrement.CleChiffrementAbsente:
        raise ErreurApi(
            "chiffrement_non_configure",
            "Le serveur ne peut pas stocker de secret (CLE_CHIFFREMENT_SECRETS absente) : contactez l'administrateur de l'application.",
            503,
        ) from None
    # raccourci: aucun verrou sur le cabinet pendant l'onboarding. Plafond :
    # deux PUT simultanés du titulaire peuvent chacun créer un webhook chez
    # Yousign et n'en garder qu'un en base (l'autre commit échoue, webhook
    # orphelin, quota consommé). Upgrade : `SELECT ... FOR UPDATE` sur
    # `Cabinet` avant `compte_du_cabinet`.
    existant = compte_du_cabinet(session, cabinet.id)
    service = ServiceYousign(signature_yousign.ouvrir_session(email, mot_de_passe), "")
    ancien_retire = False
    try:
        try:
            if _mfa_active(service.lire_compte().get("mfaFactors")):
                raise DoubleAuthentification("La double authentification est active sur ce compte Yousign.")
            espace_id, espace_nom = _choisir_espace(service.lister_espaces(), workspace_id)
            restants = service.webhooks_restants()
            # « Récupérable » : NOTRE ancien webhook, ET Yousign le confirme
            # encore présent (pas seulement `webhook_id` posé en base : le
            # titulaire a pu changer de compte Yousign entre-temps).
            recuperable = 1 if (
                existant is not None
                and existant.webhook_id
                and service.webhook_existe(existant.webhook_id)
            ) else 0
            if restants is not None and restants + recuperable < 1:
                raise ErreurApi(
                    "quota_webhooks_atteint",
                    "Le compte Youtrust (Yousign) a atteint son nombre maximal de notifications (webhooks). Supprimez-en une dans les réglages développeurs de Youtrust, puis réessayez.",
                    409,
                )
            if recuperable:
                try:
                    service.supprimer_webhook(existant.webhook_id)
                except SessionExpiree:
                    raise
                except ErreurSignature:
                    logger.warning("Ancien webhook Yousign %s non retiré.", existant.webhook_id)
                else:
                    ancien_retire = True
            jeton = secrets.token_urlsafe(32)
            webhook_id, secret = service.creer_webhook(url_webhook(jeton), espace_id)
        except (ErreurSignature, KeyError, ValueError, TypeError, AttributeError) as erreur:
            if ancien_retire:
                _perdre_le_webhook(session, existant)
            if isinstance(erreur, ErreurSignature):
                raise _traduire(erreur) from erreur
            raise ErreurApi("yousign_refus", MESSAGES["yousign_refus"][1], 502) from erreur
    finally:
        _fermer_session(service)
    # raccourci: si ce commit échoue (contrainte d'unicité `cabinet_id`,
    # écriture concurrente avec le raccourci ci-dessus), le webhook déjà
    # créé chez Yousign reste orphelin et consomme le quota. Plafond : quota
    # rongé sans ligne en base. Upgrade : même verrou, posé avant l'appel.
    maintenant = _maintenant()
    compte = existant or CompteSignature(cabinet_id=cabinet.id)
    compte.email_chiffre = email_chiffre
    compte.mot_de_passe_chiffre = mot_de_passe_chiffre
    compte.workspace_id = espace_id
    compte.workspace_nom = espace_nom
    compte.webhook_id = webhook_id
    compte.webhook_secret_chiffre = chiffrement.chiffrer(secret)
    compte.jeton_webhook = jeton
    compte.consentement_le = maintenant
    compte.consentement_par = utilisateur.id
    compte.etat = "connecte"
    compte.message = None
    compte.dernier_controle_le = maintenant
    session.add(compte)
    session.commit()
    return etat(session, utilisateur)


def _perdre_le_webhook(session: SessionSql, compte: CompteSignature) -> None:
    compte.webhook_id = None
    compte.webhook_secret_chiffre = None
    compte.etat = "a_reconnecter"
    compte.message = MESSAGE_WEBHOOK_PERDU
    compte.dernier_controle_le = _maintenant()
    session.commit()


def tester(session: SessionSql, utilisateur: Utilisateur) -> dict:
    """Appel réel : connexion, double authentification, espace, webhook.
    Yousign injoignable ou qui bride : erreur, rien ne change."""
    cabinet = cabinet_du(session, utilisateur)
    exiger_titulaire(session, cabinet, utilisateur)
    compte = compte_du_cabinet(session, cabinet.id)
    if compte is None:
        raise ErreurApi("compte_signature_absent", MESSAGE_COMPTE_ABSENT, 409)
    service = service_du_compte(session, compte)
    if service is None:
        nouvel_etat, message = "a_reconnecter", MESSAGE_ILLISIBLE
    else:
        try:
            if _mfa_active(service.lire_compte().get("mfaFactors")):
                raise DoubleAuthentification("La double authentification est active sur ce compte Yousign.")
            if compte.workspace_id not in {i for i, _ in service.lister_espaces()}:
                nouvel_etat, message = "a_reconnecter", MESSAGE_ESPACE_PERDU
            elif not compte.webhook_id or not service.webhook_existe(compte.webhook_id):
                nouvel_etat, message = "a_reconnecter", MESSAGE_WEBHOOK_PERDU
            else:
                nouvel_etat, message = "connecte", None
        except SessionExpiree as erreur:
            nouvel_etat, message = "a_reconnecter", _traduire(erreur).message
        except (ErreurSignature, KeyError, ValueError, TypeError, AttributeError) as erreur:
            if isinstance(erreur, ErreurSignature):
                raise _traduire(erreur) from erreur
            raise ErreurApi("yousign_refus", MESSAGES["yousign_refus"][1], 502) from erreur
        finally:
            _fermer_session(service)
    compte.etat, compte.message, compte.dernier_controle_le = nouvel_etat, message, _maintenant()
    session.commit()
    return etat(session, utilisateur)


def supprimer(session: SessionSql, utilisateur: Utilisateur) -> None:
    """Retire NOTRE webhook chez Yousign au mieux, puis efface la ligne.
    Sans compte : rien à faire, pas d'erreur."""
    cabinet = cabinet_du(session, utilisateur)
    exiger_titulaire(session, cabinet, utilisateur)
    compte = compte_du_cabinet(session, cabinet.id)
    if compte is None:
        return
    if compte.webhook_id:
        # Rien à retirer chez Yousign sans webhook : pas de service à
        # construire (donc pas de session à ouvrir ni à fermer).
        service = service_du_compte(session, compte)
        if service is not None:
            try:
                service.supprimer_webhook(compte.webhook_id)
            except ErreurSignature:
                # raccourci: le retrait « au mieux » peut échouer (5xx, réseau,
                # droits) et laisser le webhook orphelin chez Yousign, quota
                # consommé. Plafond : orphelin non nettoyé automatiquement.
                # Upgrade : file de reprise qui rejoue le DELETE plus tard.
                logger.warning("Webhook Yousign %s non retiré à la suppression du compte.", compte.webhook_id)
            finally:
                _fermer_session(service)
    session.delete(compte)
    session.commit()


MESSAGE_SESSION_REFUSEE_A_L_USAGE = (
    "La session Youtrust (Yousign) du cabinet a été refusée pendant une opération : le "
    "titulaire doit vérifier les accès dans Réglages, Compte, Signature "
    "électronique."
)


def _message_apres_refus(erreur) -> str:
    """Le message stocké quand une opération (envoi, annulation,
    rapatriement des PDF signés) découvre que la session Yousign du cabinet
    est refusée, à la place de `str(erreur)` brut (parfois technique, en
    anglais, ou muet sur quoi faire).

    `au_refus` (signature_yousign.py) ne
    transmet que `str(erreur)`, jamais l'exception : `_traduire` attend une
    `ErreurSignature` et lève `AttributeError` sur un `str` (accès à
    `.statut`), d'où le message fixe en pratique. L'appel à `_traduire`
    reste écrit pour le jour où `au_refus` transmettrait l'exception
    elle-même, auquel cas il rendrait le motif précis du refus."""
    try:
        return _traduire(erreur).message
    except AttributeError:
        return MESSAGE_SESSION_REFUSEE_A_L_USAGE


def service_du_compte(session: SessionSql, compte: CompteSignature) -> ServiceYousign | None:
    """L'adaptateur de CE compte, ou `None` si ses accès sont illisibles
    (clé de chiffrement changée). Un refus de session à l'usage passe le
    compte « à reconnecter »."""
    email, mot_de_passe = _lire(compte.email_chiffre), _lire(compte.mot_de_passe_chiffre)
    if not email or not mot_de_passe:
        return None
    compte_id = compte.id
    return ServiceYousign(
        signature_yousign.ouvrir_session(email, mot_de_passe),
        compte.workspace_id,
        au_refus=lambda erreur: marquer_a_reconnecter(
            session, compte_id, _message_apres_refus(erreur)
        ),
    )


def marquer_a_reconnecter(session: SessionSql, compte_id: uuid.UUID, message: str) -> None:
    compte = session.get(CompteSignature, compte_id)
    if compte is None:
        return
    compte.etat, compte.message, compte.dernier_controle_le = "a_reconnecter", message, _maintenant()
    session.commit()
