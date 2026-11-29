"""Connexion par email et mot de passe (route publique).

`POST /api/v1/auth/connexion` rend un jeton de session (`app/auth.py`). Un
email inconnu, un compte inactif et un mauvais mot de passe rendent la même
réponse 401 `identifiants_invalides` : la route ne dit pas quels comptes
existent.
"""

from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.auth import emettre_jeton, hacher_mot_de_passe, verifier_mot_de_passe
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
