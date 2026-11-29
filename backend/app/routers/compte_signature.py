"""Le compte Yousign du cabinet. Routes minces : les règles
(titulaire seul, onboarding, rien stocké sur échec) vivent dans
`services/compte_signature.py`."""

from fastapi import APIRouter, Response

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.schemas.compte_signature import CorpsCompteYousign, EtatCompteYousign
from app.services import compte_signature

router = APIRouter()


@router.get("/reglages/yousign", response_model=EtatCompteYousign)
def lire_compte_yousign(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    return compte_signature.etat(session, utilisateur)


@router.put("/reglages/yousign", response_model=EtatCompteYousign)
def enregistrer_compte_yousign(corps: CorpsCompteYousign, session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    return compte_signature.enregistrer(
        session, utilisateur,
        email=corps.email, mot_de_passe=corps.mot_de_passe,
        workspace_id=corps.workspace_id, consentement=corps.consentement,
    )


@router.post("/reglages/yousign/test", response_model=EtatCompteYousign)
def tester_compte_yousign(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    return compte_signature.tester(session, utilisateur)


@router.delete("/reglages/yousign", status_code=204)
def supprimer_compte_yousign(session: SessionDep, utilisateur: UtilisateurDep) -> Response:
    compte_signature.supprimer(session, utilisateur)
    return Response(status_code=204)
