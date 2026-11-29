"""Changement de mot de passe par l'utilisateur connecté.

`POST /api/v1/mot-de-passe/changement` : l'ancien mot de passe est vérifié,
le nouveau est haché (scrypt) et `doit_changer_mdp` repasse à faux. Seule
route ouverte à un compte au mot de passe provisoire (`app/auth.py`). Les
jetons émis avant le changement sont révoqués : le front se reconnecte.
"""

import math
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.auth import UtilisateurDep, hacher_mot_de_passe, verifier_mot_de_passe
from app.db import SessionDep
from app.erreurs import ErreurApi

router = APIRouter()


def _au_plus_72_octets(valeur: str) -> str:
    if len(valeur.encode()) > 72:
        raise ValueError("72 octets au plus.")
    return valeur


NouveauMotDePasse = Annotated[str, Field(min_length=8), AfterValidator(_au_plus_72_octets)]


class ChangementMotDePasse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ancien: str
    nouveau: NouveauMotDePasse


@router.post("/mot-de-passe/changement", status_code=204)
def changer_mot_de_passe(
    corps: ChangementMotDePasse,
    requete: Request,
    utilisateur: UtilisateurDep,
    session: SessionDep,
) -> Response:
    if not verifier_mot_de_passe(corps.ancien, utilisateur.mot_de_passe_hash):
        raise ErreurApi(
            "mot_de_passe_incorrect", "L'ancien mot de passe est incorrect.", 403
        )
    if corps.nouveau == corps.ancien:
        raise ErreurApi(
            "champs_invalides", "Le nouveau mot de passe doit différer de l'ancien.", 422
        )
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(corps.nouveau)
    utilisateur.doit_changer_mdp = False
    # Coupure des jetons antérieurs, y compris celui de cette requête.
    utilisateur.jetons_invalides_avant = max(
        datetime.now(timezone.utc) - timedelta(seconds=1),
        datetime.fromtimestamp(requete.state.iat_jeton, timezone.utc),
    )
    session.commit()
    # Un jeton émis la même seconde serait refusé (`iat <= coupure`) : on rend
    # la main à la seconde suivante, pour que la reconnexion soit acceptée.
    time.sleep(
        max(0.0, math.floor(utilisateur.jetons_invalides_avant.timestamp()) + 1 - time.time())
    )
    return Response(status_code=204)
