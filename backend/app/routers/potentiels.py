"""Potentiels business d'une personne : état courant, mutations et historique
des estimations."""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Response
from sqlalchemy.orm import Session as SessionSql, aliased

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import EstimationBusiness, Potentiel
from app.models.crm import Opportunite
from app.models.organisation import Utilisateur
from app.schemas.potentiels import (
    CorpsCreationPotentiels,
    ElementEstimation,
    ElementPotentiel,
    EnveloppeHistorique,
    EnveloppeLignesCreees,
    EnveloppePotentiels,
    PatchPotentiel,
    TotauxPotentiel,
)
from app.services import bilan_foyer, lcbft_declenchement
from app.services.personnes import (
    nom_affichage,
    nom_affichage_py,
    personne_du_perimetre,
    personne_visible,
)
from app.services.potentiels import (
    CHAMPS_MONTANTS,
    agregats_potentiel,
    ecrire_estimation,
)

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

# Auteur d'une estimation, dénormalisé "Prénom Nom" pour l'historique.
Auteur = aliased(Utilisateur, name="auteur")
AUTEUR_NOM = nom_affichage(Auteur.prenom, Auteur.nom).label("auteur_nom")


def _potentiel_perimetre(
    session: SessionSql, utilisateur: Utilisateur, potentiel_id: uuid.UUID
) -> Potentiel:
    """Hors périmètre se lit exactement comme inconnu : la garde de la
    personne dirait « Personne introuvable. » et trahirait qu'un potentiel
    porte cet identifiant."""
    potentiel = session.get(Potentiel, potentiel_id)
    if potentiel is None or not personne_visible(
        session, utilisateur, potentiel.personne_id
    ):
        raise introuvable("Potentiel introuvable.")
    return potentiel


def _etape_en_cours(session: SessionSql, personne_id: uuid.UUID) -> str | None:
    """Étape de l'opportunité `en_cours` de la personne, `None` si pas de pipe."""
    return session.execute(
        sa.select(Opportunite.etape).where(
            Opportunite.personne_id == personne_id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()


def _statut_opportunite(session: SessionSql, personne_id: uuid.UUID) -> str | None:
    """L'état de pipe de la personne, `None` si elle n'a JAMAIS eu
    d'opportunité. L'opportunité `en_cours` d'abord, la plus récente sinon :
    la fiche a besoin de savoir qu'un dossier est SIGNÉ, pas seulement qu'il
    est sorti du pipe."""
    en_cours = session.execute(
        sa.select(Opportunite.statut).where(
            Opportunite.personne_id == personne_id,
            Opportunite.statut == "en_cours",
        )
    ).scalar_one_or_none()
    if en_cours is not None:
        return en_cours
    return session.execute(
        sa.select(Opportunite.statut)
        .where(Opportunite.personne_id == personne_id)
        .order_by(Opportunite.created_at.desc(), Opportunite.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _journaliser(
    session: SessionSql, personne_id: uuid.UUID, utilisateur: Utilisateur
) -> None:
    """Ligne `estimation_business` après toute mutation. Aucune écriture si
    la personne n'a pas d'opportunité `en_cours`."""
    etape = _etape_en_cours(session, personne_id)
    if etape is not None:
        ecrire_estimation(session, personne_id, etape, None, utilisateur.id)


def _refuser_sans_montant() -> None:
    raise ErreurApi(
        "montant_requis",
        "Un montant de potentiel non nul est requis pour au moins une ligne.",
        409,
    )


@router.get("/personnes/{personne_id}/potentiels")
def lister_potentiels(
    personne_id: uuid.UUID, utilisateur: UtilisateurDep, session: SessionDep
) -> EnveloppePotentiels:
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    lignes = (
        session.execute(
            sa.select(Potentiel)
            .where(Potentiel.personne_id == personne_id)
            .order_by(Potentiel.created_at, Potentiel.id)
        )
        .scalars()
        .all()
    )
    # Le bilan lu PAR MEMBRE (`bilan_lu_pour`) : les objectifs sont une clé
    # COMMUNE du foyer, ils vivent sur la ligne de référence. Lire la ligne
    # propre rendrait vide le bilan d'un conjoint parfaitement rempli.
    bilan = lcbft_declenchement.bilan_lu_pour(session, utilisateur, personne)
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne.conseiller_id is not None
        else None
    )
    return EnveloppePotentiels(
        elements=[ElementPotentiel.model_validate(ligne) for ligne in lignes],
        totaux=TotauxPotentiel(**agregats_potentiel(session, personne_id)),
        etape_en_cours=_etape_en_cours(session, personne_id),
        statut_opportunite=_statut_opportunite(session, personne_id),
        statut_personne=personne.statut,
        conseiller_id=personne.conseiller_id,
        conseiller_nom=(
            nom_affichage_py(conseiller.prenom, conseiller.nom) if conseiller else None
        ),
        objectifs_bilan=bilan_foyer.objectifs_du_bilan(bilan),
    )


@router.post("/personnes/{personne_id}/potentiels", status_code=201)
def creer_potentiels(
    personne_id: uuid.UUID,
    corps: CorpsCreationPotentiels,
    utilisateur: UtilisateurDep,
    session: SessionDep,
) -> EnveloppeLignesCreees:
    personne_du_perimetre(session, utilisateur, personne_id)

    lignes_valides = [ligne for ligne in corps.lignes if ligne.a_montant_positif()]
    if not lignes_valides:
        _refuser_sans_montant()

    crees = []
    for ligne in lignes_valides:
        potentiel = Potentiel(
            personne_id=personne_id,
            auteur_id=utilisateur.id,
            **ligne.model_dump(),
        )
        session.add(potentiel)
        crees.append(potentiel)
    session.flush()

    _journaliser(session, personne_id, utilisateur)
    session.commit()

    return EnveloppeLignesCreees(
        elements=[ElementPotentiel.model_validate(potentiel) for potentiel in crees]
    )


@router.patch("/potentiels/{potentiel_id}")
def modifier_potentiel(
    potentiel_id: uuid.UUID,
    corps: PatchPotentiel,
    utilisateur: UtilisateurDep,
    session: SessionDep,
) -> ElementPotentiel:
    potentiel = _potentiel_perimetre(session, utilisateur, potentiel_id)
    donnees = corps.model_dump(exclude_unset=True)

    # Même garde que le POST, évaluée sur l'état APRÈS patch (champs non
    # envoyés compris, `null` explicite compté comme 0) : une ligne sans plus
    # aucun montant strictement positif est refusée avant toute écriture.
    # Sans elle, un PATCH de zéros effacerait silencieusement des montants
    # stockés qu'un POST aurait refusés.
    if not any(
        (donnees.get(champ, getattr(potentiel, champ)) or 0) > 0
        for champ in CHAMPS_MONTANTS
    ):
        _refuser_sans_montant()

    for champ, valeur in donnees.items():
        setattr(potentiel, champ, valeur)
    session.flush()

    _journaliser(session, potentiel.personne_id, utilisateur)
    session.commit()
    session.refresh(potentiel)
    return ElementPotentiel.model_validate(potentiel)


@router.delete("/potentiels/{potentiel_id}", status_code=204)
def supprimer_potentiel(
    potentiel_id: uuid.UUID, utilisateur: UtilisateurDep, session: SessionDep
) -> Response:
    """Sans proposition ni affaire, rien n'engage une ligne : elle se
    supprime toujours. Le journal d'estimations garde la trace des montants
    passés. Le pipe ne sort pas pour autant : la signature est un geste
    explicite (`POST /prospects/{id}/signature`), jamais l'effet d'une
    suppression."""
    potentiel = _potentiel_perimetre(session, utilisateur, potentiel_id)
    personne_id = potentiel.personne_id
    session.delete(potentiel)
    session.flush()
    _journaliser(session, personne_id, utilisateur)
    session.commit()
    return Response(status_code=204)


@router.get("/personnes/{personne_id}/potentiels/historique")
def lister_historique(
    personne_id: uuid.UUID, utilisateur: UtilisateurDep, session: SessionDep
) -> EnveloppeHistorique:
    personne_du_perimetre(session, utilisateur, personne_id)

    lignes = session.execute(
        sa.select(EstimationBusiness, AUTEUR_NOM)
        .join(Opportunite, EstimationBusiness.opportunite_id == Opportunite.id)
        .outerjoin(Auteur, EstimationBusiness.auteur_id == Auteur.id)
        .where(Opportunite.personne_id == personne_id)
        .order_by(EstimationBusiness.created_at.desc(), EstimationBusiness.id.desc())
    ).all()

    return EnveloppeHistorique(
        elements=[
            ElementEstimation(
                id=estimation.id,
                etape=estimation.etape,
                etape_precedente=estimation.etape_precedente,
                montant_pu=estimation.montant_pu,
                montant_pp_annualise=estimation.montant_pp_annualise,
                montant_ps=estimation.montant_ps,
                prime_annuelle_ht=estimation.prime_annuelle_ht,
                auteur_id=estimation.auteur_id,
                auteur_nom=auteur_nom,
                created_at=estimation.created_at,
            )
            for estimation, auteur_nom in lignes
        ]
    )
