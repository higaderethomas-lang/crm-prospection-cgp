"""Authentification : jetons de session signés localement (HS256).

Seul point de contact du code avec l'authentification : aucun autre module ne
lit le header `Authorization` ni ne vérifie un jeton.

- Connexion (`routers/auth.py`) : email et mot de passe, vérifiés contre
  l'empreinte scrypt de `utilisateur.mot_de_passe_hash`, rendent un JWT HS256
  signé par `JWT_SECRET`, claims `sub` (utilisateur.id), `iat`, `exp` (12 h par
  défaut) et `doit_changer_mdp`.
- Chaque requête `/api/v1` passe par `utilisateur_courant`, qui vérifie le
  jeton et résout l'utilisateur.
- Un compte au mot de passe provisoire (`doit_changer_mdp`) n'ouvre que la
  route de changement de mot de passe.
"""

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
import sqlalchemy as sa
from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.db import SessionDep
from app.erreurs import ErreurApi
from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet
from app.services.ia import plafond as plafond_ia

ALGORITHME_JETON = "HS256"

# La seule route ouverte à un compte au mot de passe provisoire.
CHEMIN_CHANGEMENT_MDP = "/api/v1/mot-de-passe/changement"

# Paramètres scrypt (hashlib, stdlib) : n = 2**14, r = 8, p = 1, 64 octets.
# Format stocké : `scrypt$<n>$<r>$<p>$<sel b64>$<empreinte b64>`, auto-décrit
# pour qu'un changement de coût reste lisible sur les empreintes anciennes.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_LONGUEUR = 64


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    sel = secrets.token_bytes(16)
    empreinte = hashlib.scrypt(
        mot_de_passe.encode(), salt=sel, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
        dklen=SCRYPT_LONGUEUR,
    )
    return "$".join((
        "scrypt", str(SCRYPT_N), str(SCRYPT_R), str(SCRYPT_P),
        base64.b64encode(sel).decode(), base64.b64encode(empreinte).decode(),
    ))


def verifier_mot_de_passe(mot_de_passe: str, empreinte_stockee: str | None) -> bool:
    """Comparaison en temps constant. Une empreinte absente ou illisible vaut
    un refus, jamais une exception."""
    if not empreinte_stockee:
        return False
    try:
        nom, n, r, p, sel, attendue = empreinte_stockee.split("$")
        if nom != "scrypt":
            return False
        attendue_octets = base64.b64decode(attendue)
        calculee = hashlib.scrypt(
            mot_de_passe.encode(), salt=base64.b64decode(sel), n=int(n), r=int(r),
            p=int(p), dklen=len(attendue_octets),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calculee, attendue_octets)


def emettre_jeton(utilisateur: Utilisateur) -> tuple[str, datetime]:
    """Jeton de session de l'utilisateur et son instant d'expiration."""
    maintenant = datetime.now(timezone.utc)
    expire_le = maintenant + timedelta(hours=reglages.jwt_duree_heures)
    charge = {
        "sub": str(utilisateur.id),
        "iat": int(maintenant.timestamp()),
        "exp": int(expire_le.timestamp()),
        "doit_changer_mdp": bool(utilisateur.doit_changer_mdp),
    }
    return jwt.encode(charge, reglages.jwt_secret, algorithm=ALGORITHME_JETON), expire_le


def utilisateur_courant(
    requete: Request,
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Utilisateur:
    """Utilisateur derrière la requête. Dépendance de tous les endpoints."""
    jeton = _jeton_bearer(authorization)
    sub, iat, doit_changer_mdp = _sub_verifie(jeton)
    utilisateur = session.get(Utilisateur, sub)
    if utilisateur is None or not utilisateur.actif:
        requete.state.cause_auth = f"sub={sub}"
        raise ErreurApi(
            "compte_non_provisionne",
            "Compte inconnu ou désactivé. Contactez l'administrateur.",
            401,
        )
    if (
        utilisateur.jetons_invalides_avant is not None
        # `iat` est en secondes : un jeton émis la seconde même de la coupure
        # est déjà refusé.
        and iat <= int(utilisateur.jetons_invalides_avant.timestamp())
    ):
        raise ErreurApi("non_authentifie", "Session révoquée, reconnectez-vous.", 401)
    if doit_changer_mdp and requete.url.path != CHEMIN_CHANGEMENT_MDP:
        # 403 et non 401 : le jeton est bon, se reconnecter ne servirait à rien.
        raise ErreurApi(
            "mot_de_passe_a_changer",
            "Changez votre mot de passe provisoire pour continuer.",
            403,
        )
    requete.state.doit_changer_mdp = doit_changer_mdp
    requete.state.iat_jeton = iat
    # Lu par JournalRequetesMiddleware (app/journalisation.py).
    requete.state.utilisateur = utilisateur.email
    # Le plafond du jour de l'IA vaut par cabinet (`services/ia/plafond.py`).
    plafond_ia.noter_utilisateur(utilisateur.id)
    # Une requête, un périmètre : la garde d'écriture le reposera si elle
    # s'applique (les tests partagent une session entre requêtes).
    session.info.pop(ECRITURE_DU_DOSSIER_EN_COURS, None)
    return utilisateur


def _sub_verifie(jeton: str) -> tuple[uuid.UUID, int, bool]:
    """`sub`, `iat` et le drapeau du mot de passe provisoire d'un jeton
    vérifié (signature, expiration). Toute défaillance vaut 401, sans détailler
    la cause au client."""
    try:
        claims = jwt.decode(
            jeton,
            key=reglages.jwt_secret,
            algorithms=[ALGORITHME_JETON],
            options={"require": ["exp", "sub", "iat"]},
        )
        return (
            uuid.UUID(claims["sub"]),
            int(claims["iat"]),
            claims.get("doit_changer_mdp") is True,
        )
    except (jwt.exceptions.PyJWTError, ValueError, TypeError) as exc:
        raise ErreurApi("non_authentifie", "Jeton invalide ou expiré.", 401) from exc


def _jeton_bearer(authorization: str | None) -> str:
    if not authorization:
        raise ErreurApi("non_authentifie", "Header Authorization absent.", 401)
    schema, _, jeton = authorization.partition(" ")
    if schema.lower() != "bearer" or not jeton.strip():
        raise ErreurApi(
            "non_authentifie", "Header Authorization mal formé (Bearer attendu).", 401
        )
    return jeton.strip()


def cabinets_visibles(
    session: SessionSql, utilisateur: Utilisateur
) -> list[uuid.UUID] | None:
    """Périmètre de visibilité. `None` = aucune restriction.

    Hors de ces cabinets, une ressource est traitée comme inexistante (404),
    jamais comme interdite (403).
    """
    if utilisateur.role_global == "admin_groupe":
        return None
    if utilisateur.role_global == "responsable_reseau":
        requete = (
            sa.select(Cabinet.id)
            .join(Reseau, Cabinet.reseau_id == Reseau.id)
            .where(Reseau.responsable_id == utilisateur.id)
        )
    else:
        requete = sa.select(UtilisateurCabinet.cabinet_id).where(
            UtilisateurCabinet.utilisateur_id == utilisateur.id
        )
    return list(session.execute(requete).scalars())


def est_titulaire(
    session: SessionSql, utilisateur_id: uuid.UUID, cabinet_id: uuid.UUID
) -> bool:
    """Titulaire de CE cabinet : le rattachement `role = titulaire`, seule
    source. `cabinet.titulaire_id` n'en est que la
    copie, alignée à chaque écriture de rattachements ; la lire dans une garde
    ferait d'un même utilisateur un titulaire sur un écran et un conseiller
    sur l'autre dès qu'une donnée posée hors API les désaccorde."""
    return (
        session.execute(
            sa.select(UtilisateurCabinet.cabinet_id).where(
                UtilisateurCabinet.utilisateur_id == utilisateur_id,
                UtilisateurCabinet.cabinet_id == cabinet_id,
                UtilisateurCabinet.role == "titulaire",
            )
        ).first()
        is not None
    )


def exiger_master(utilisateur: Utilisateur) -> None:
    """Un réglage de toute la plateforme (hypothèses du bilan) : l'admin
    groupe seul, ni le responsable de réseau ni un conseiller."""
    if utilisateur.role_global != "admin_groupe":
        raise ErreurApi("acces_interdit", "Réglage réservé à l'administrateur de la plateforme.", 403)


def peut_regler_ia(session: SessionSql, utilisateur: Utilisateur) -> bool:
    """La clé Mistral sert toute l'installation : l'admin groupe la règle, et
    le titulaire d'un cabinet, qui dirige l'installation d'un cabinet seul.
    Ni le conseiller, ni l'assistante, ni le responsable conformité."""
    if utilisateur.role_global == "admin_groupe":
        return True
    return (
        session.execute(
            sa.select(UtilisateurCabinet.cabinet_id).where(
                UtilisateurCabinet.utilisateur_id == utilisateur.id,
                UtilisateurCabinet.role == "titulaire",
            )
        ).first()
        is not None
    )


def exiger_reglage_ia(session: SessionSql, utilisateur: Utilisateur) -> None:
    """403 hors des rôles de `peut_regler_ia`."""
    if not peut_regler_ia(session, utilisateur):
        raise ErreurApi(
            "acces_interdit",
            "Réglage réservé à l'administrateur ou au titulaire du cabinet.",
            403,
        )


# Raccourci d'annotation pour les routeurs : `utilisateur: UtilisateurDep`.
UtilisateurDep = Annotated[Utilisateur, Depends(utilisateur_courant)]


# ─── Écriture des dossiers par rôle de cabinet ───

#: Les rôles de rattachement qui ÉCRIVENT les dossiers de leur périmètre : le
#: conseiller (son portefeuille, borné par `conseiller_impose`), le titulaire
#: et l'assistante (le cabinet entier). Le responsable conformité n'y est pas :
#: il VOIT le cabinet entier et ne réécrit pas ce qu'il contrôle.
ROLES_QUI_ECRIVENT_LES_DOSSIERS = frozenset({"conseiller", "titulaire", "assistante"})

#: Les rôles de rattachement qui ouvrent l'ÉCRITURE du cabinet entier
#: La lecture l'est aussi par le responsable conformité, rôle ou
#: cumul (`services.personnes.conseiller_impose`) ; l'écriture, non : un
#: conseiller qui cumule la conformité lit le cabinet et n'écrit que son
#: portefeuille.
ROLES_QUI_ECRIVENT_LE_CABINET = frozenset({"titulaire", "assistante"})

#: Clé de `session.info` posée par `ecriture_du_dossier` sur une écriture
#: gardée : `conseiller_impose` y lit qu'il borne une écriture, pas une
#: lecture. La session est celle de la requête (dépendance mise en cache).
ECRITURE_DU_DOSSIER_EN_COURS = "ecriture_du_dossier_en_cours"

#: Les écritures HTTP. Un GET ne passe jamais par la garde.
METHODES_D_ECRITURE = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Les routes des routeurs gardés que le responsable conformité garde : des
#: calculs sans persistance que les écrans de LECTURE appellent (la
#: vérification de doublons). Le contrôle LCB-FT et la levée d'un gel vivent
#: dans des routeurs non gardés (`lcbft`, `criblage`). Chemins SANS le
#: préfixe de montage `/api/v1` : FastAPI pose dans `scope["route"]` la route
#: d'origine du routeur, telle que déclarée.
ECRITURES_DU_CONTROLE = frozenset({
    ("POST", "/crm/doublons"),
})

MESSAGE_ECRITURE_DOSSIER = (
    "Opération réservée au conseiller du dossier, à l'assistante et au "
    "titulaire du cabinet : le responsable conformité consulte et contrôle, "
    "il ne modifie pas le dossier."
)


def ecrit_les_dossiers(session: SessionSql, utilisateur: Utilisateur) -> bool:
    """Vrai si l'utilisateur écrit les dossiers (personnes, rendez-vous,
    documents) de son périmètre. Un rôle groupe garde ses
    droits : la garde ne porte que sur les rôles de cabinet.

    **Le rôle le plus large l'emporte**, comme pour la lecture
    (`conseiller_impose`) : un responsable conformité d'un cabinet qui est
    conseiller dans un autre écrit. Un responsable conformité CUMULÉ sur un
    rôle de conseiller, de titulaire ou d'assistante (drapeau du
    rattachement) garde les écritures de ce rôle :
    le cumul ajoute, il ne retire rien.

    Un compte SANS rattachement n'est pas refusé ici : il ne voit aucun
    dossier, et sa réponse reste le 404 du périmètre, pas un 403 qui
    annoncerait une capacité à un compte qui n'a aucun rôle."""
    if utilisateur.role_global is not None:
        return True
    roles = set(
        session.execute(
            sa.select(UtilisateurCabinet.role).where(
                UtilisateurCabinet.utilisateur_id == utilisateur.id
            )
        ).scalars()
    )
    return not roles or bool(roles & ROLES_QUI_ECRIVENT_LES_DOSSIERS)


def ecriture_du_dossier(
    requete: Request, session: SessionDep, utilisateur: UtilisateurDep
) -> None:
    """Garde des routeurs du dossier client (`APIRouter(dependencies=...)`) :
    403 `acces_interdit` sur toute écriture d'un rôle qui ne les porte pas.

    REFUS PAR DÉFAUT : posée sur le routeur, pas sur l'endpoint, une route
    ajoutée demain est gardée sans qu'on y pense. Une capacité, donc un 403
    avant toute lecture de la cible ; le
    périmètre reste un 404. `/moi` en sert le booléen
    (`ecrit_les_dossiers`) pour que l'écran n'offre pas le geste."""
    if requete.method not in METHODES_D_ECRITURE:
        return
    route = requete.scope.get("route")
    if (requete.method, getattr(route, "path", "")) in ECRITURES_DU_CONTROLE:
        return
    exiger_ecriture_du_dossier(session, utilisateur)


def exiger_ecriture_du_dossier(session: SessionSql, utilisateur: Utilisateur) -> None:
    """Le corps de la garde, pour une route qui écrit sans en avoir la
    méthode (un GET qui pose une valeur : la relecture d'un enrichissement).
    403 sans la capacité ; sinon le
    périmètre de la requête devient celui d'ÉCRITURE (404 hors de lui)."""
    if not ecrit_les_dossiers(session, utilisateur):
        raise ErreurApi("acces_interdit", MESSAGE_ECRITURE_DOSSIER, 403)
    session.info[ECRITURE_DU_DOSSIER_EN_COURS] = True


#: À poser sur un `APIRouter` (ou un endpoint isolé) du dossier client.
ECRITURE_DU_DOSSIER = [Depends(ecriture_du_dossier)]
