"""Recherche globale du CRM : personnes du périmètre, tous
statuts confondus, pour la palette de commande (Cmd+K)."""

import uuid
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.models.crm import Personne
from app.pagination import appliquer_recherche_par_mots
from app.services.personnes import restreindre_au_perimetre

router = APIRouter()

LIMITE_RESULTATS = 20


class ElementRecherche(BaseModel):
    id: uuid.UUID
    nom: str
    prenom: str | None
    statut: Literal["lead", "prospect"]


class ListeRecherche(BaseModel):
    elements: list[ElementRecherche]


@router.get("/crm/recherche", response_model=ListeRecherche)
def rechercher(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    # Borné : un terme de recherche n'a jamais 200
    # caractères, et un ILIKE sans borne se promène dans la base.
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> dict:
    motif = (q or "").strip()
    if not motif:
        return {"elements": []}

    requete = restreindre_au_perimetre(
        session,
        sa.select(Personne.id, Personne.nom, Personne.prenom, Personne.statut),
        utilisateur,
    )
    # Mot à mot : « Roger DUMAS » rendait 0 en cherchant la chaîne entière,
    # aucune colonne ne portant les deux.
    requete = appliquer_recherche_par_mots(
        requete, motif, [Personne.nom, Personne.prenom, Personne.email, Personne.telephone]
    )
    requete = requete.order_by(Personne.nom.asc(), Personne.id.asc()).limit(LIMITE_RESULTATS)
    lignes = session.execute(requete).all()
    return {"elements": [ElementRecherche(**ligne._mapping) for ligne in lignes]}
