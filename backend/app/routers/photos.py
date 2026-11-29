"""Photo de profil d'une personne : servie derrière notre API, jamais
directement depuis le stockage (bucket privé : le front ne parle jamais au
stockage)."""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Response

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import introuvable
from app.models.crm import Personne
from app.services.personnes import restreindre_au_perimetre
from app.services.stockage_photos import telecharger_photo

router = APIRouter()


@router.get("/personnes/{personne_id}/photo")
def lire_photo(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    requete = restreindre_au_perimetre(
        session, sa.select(Personne).where(Personne.id == personne_id), utilisateur
    )
    personne = session.execute(requete).scalar_one_or_none()
    if personne is None or personne.photo_url is None:
        raise introuvable("Photo introuvable.")
    resultat = telecharger_photo(personne_id)
    if resultat is None:
        raise introuvable("Photo introuvable.")
    contenu, content_type = resultat
    return Response(
        content=contenu,
        media_type=content_type,
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
            # Poste partagé : sans Vary, un changement d'utilisateur ressert
            # la photo du précédent depuis le cache navigateur pendant
            # max-age.
            "Vary": "Authorization",
        },
    )
