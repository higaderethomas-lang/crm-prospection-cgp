"""Connexion par email et mot de passe (route publique).

`POST /api/v1/auth/connexion` rend un jeton de session (`app/auth.py`). Un
email inconnu, un compte inactif et un mauvais mot de passe rendent la même
réponse 401 `identifiants_invalides` : la route ne dit pas quels comptes
existent.
"""

from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from app.auth import emettre_jeton, hacher_mot_de_passe, verifier_mot_de_passe
from app.config import reglages
from app.db import SessionDep
from app.erreurs import ErreurApi
from app.models.organisation import Utilisateur

router_public = APIRouter()

# Empreinte jetable comparée quand l'email est inconnu : le temps de réponse
# ne trahit pas l'existence du compte.
_EMPREINTE_LEURRE = hacher_mot_de_passe("leurre-jamais-valide")


class Connexion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    mot_de_passe: str


class JetonSession(BaseModel):
    jeton: str
    expire_le: datetime


@router_public.post("/auth/connexion", response_model=JetonSession)
def connexion(corps: Connexion, session: SessionDep) -> JetonSession:
    utilisateur = session.execute(
        sa.select(Utilisateur).where(
            sa.func.lower(Utilisateur.email) == corps.email.strip().lower()
        )
    ).scalar_one_or_none()
    empreinte = utilisateur.mot_de_passe_hash if utilisateur is not None else None
    valide = verifier_mot_de_passe(corps.mot_de_passe, empreinte or _EMPREINTE_LEURRE)
    if utilisateur is None or not utilisateur.actif or empreinte is None or not valide:
        raise ErreurApi(
            "identifiants_invalides", "Email ou mot de passe incorrect.", 401
        )
    jeton, expire_le = emettre_jeton(utilisateur)
    return JetonSession(jeton=jeton, expire_le=expire_le)


# Adresses de la machine elle-même. Derrière le proxy de Vite, le navigateur
# arrive aussi par là.
_HOTES_LOCAUX = {"127.0.0.1", "::1", "localhost"}


@router_public.post("/auth/connexion-automatique", response_model=JetonSession)
def connexion_automatique(requete: Request, session: SessionDep) -> JetonSession:
    """Jeton du compte `CONNEXION_AUTOMATIQUE`, sans mot de passe.

    Pour un usage sur son propre poste : désactivée par défaut, et refusée à
    toute requête qui ne vient pas de la machine (un serveur exposé sur le
    réseau garde donc l'écran de connexion)."""
    email = reglages.connexion_automatique
    if not email:
        raise ErreurApi(
            "connexion_automatique_desactivee", "Connexion automatique désactivée.", 404
        )
    hote = requete.client.host if requete.client else None
    if hote not in _HOTES_LOCAUX:
        raise ErreurApi(
            "connexion_automatique_hors_poste",
            "Connexion automatique réservée au poste local.",
            403,
        )
    utilisateur = session.execute(
        sa.select(Utilisateur).where(
            sa.func.lower(Utilisateur.email) == email.strip().lower()
        )
    ).scalar_one_or_none()
    if utilisateur is None or not utilisateur.actif:
        raise ErreurApi(
            "connexion_automatique_compte_inconnu",
            f"Le compte {email} (CONNEXION_AUTOMATIQUE) n'existe pas ou est désactivé.",
            404,
        )
    jeton, expire_le = emettre_jeton(utilisateur)
    return JetonSession(jeton=jeton, expire_le=expire_le)
