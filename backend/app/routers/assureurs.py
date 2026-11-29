"""Les assureurs avec lesquels un cabinet travaille (référentiel minimal).

Une liste par cabinet : la liste du DER des catégories a et b et les
conventions partenaires de la conformité du cabinet (`services/assureurs.py`).
Lecture : `cabinets_visibles` (hors périmètre = 404). Écriture : comme la
fiche cabinet (admin groupe, titulaire ou assistante).

Retirer un assureur le désactive (`actif = false`) : ses conventions déjà
déposées gardent leur partenaire, et le rajouter plus tard le réactive.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, StringConstraints

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.conformite_cabinet import Assureur
from app.routers.cabinet import _cabinet_visible, peut_ecrire_fiche
from app.services.assureurs import assureurs_actifs, cle_de_nom

router = APIRouter()

NomAssureur = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class CorpsAssureur(BaseModel):
    nom: NomAssureur


def _element(assureur: Assureur) -> dict[str, Any]:
    return {"id": assureur.id, "nom": assureur.nom, "actif": assureur.actif}


def _exiger_ecriture(session, utilisateur, cabinet_id: uuid.UUID) -> None:
    if not peut_ecrire_fiche(session, utilisateur, cabinet_id):
        raise ErreurApi(
            "acces_interdit",
            "Opération réservée au titulaire ou à l'assistante du cabinet.",
            403,
        )


@router.get("/cabinets/{id}/assureurs")
def lister_assureurs(
    id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> dict[str, Any]:
    cabinet = _cabinet_visible(session, utilisateur, id)
    return {"elements": [_element(a) for a in assureurs_actifs(session, cabinet.id)]}


@router.post("/cabinets/{id}/assureurs", status_code=201)
def ajouter_assureur(
    id: uuid.UUID, corps: CorpsAssureur, session: SessionDep, utilisateur: UtilisateurDep
) -> dict[str, Any]:
    cabinet = _cabinet_visible(session, utilisateur, id)
    _exiger_ecriture(session, utilisateur, cabinet.id)
    cle = cle_de_nom(corps.nom)
    existants = session.query(Assureur).filter(Assureur.cabinet_id == cabinet.id).all()
    meme = next((a for a in existants if cle_de_nom(a.nom) == cle), None)
    if meme is not None and meme.actif:
        raise ErreurApi(
            "assureur_existant",
            "Cet assureur est déjà dans la liste du cabinet.",
            409,
            {"nom": "déjà dans la liste"},
        )
    if meme is not None:
        meme.actif = True
        meme.nom = corps.nom
        assureur = meme
    else:
        assureur = Assureur(cabinet_id=cabinet.id, nom=corps.nom)
        session.add(assureur)
    session.commit()
    return _element(assureur)


@router.delete("/cabinets/{id}/assureurs/{assureur_id}", status_code=204)
def retirer_assureur(
    id: uuid.UUID, assureur_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    cabinet = _cabinet_visible(session, utilisateur, id)
    _exiger_ecriture(session, utilisateur, cabinet.id)
    assureur = session.get(Assureur, assureur_id)
    if assureur is None or assureur.cabinet_id != cabinet.id or not assureur.actif:
        raise introuvable("Assureur introuvable.")
    assureur.actif = False
    session.commit()
    return Response(status_code=204)
