"""La fiche du cabinet : son identité et les mentions réglementaires que le
DER, la lettre de mission et les pieds de page impriment.

Trois routes, portées de l'administration d'origine et réduites à la fiche :
- `GET /administration/mes-cabinets` : les cabinets où l'appelant est
  rattaché, avec son rôle ;
- `GET /administration/cabinets/{id}` : une fiche du périmètre de l'appelant
  (`cabinets_visibles`, 404 hors de lui) ;
- `PATCH /administration/cabinets/{id}` : l'admin groupe sur tous les champs,
  le titulaire et l'assistante du cabinet sur l'identité et les mentions
  réglementaires (pas la raison sociale, le statut ni les agréments).

Ni réseaux, ni utilisateurs, ni rattachements : ils se créent par la ligne de
commande (`python -m app.creer_utilisateur`).
"""

import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from sqlalchemy.orm import Session as SessionSql

from app.auth import UtilisateurDep, cabinets_visibles
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable, refuser_nuls
from app.models.organisation import Cabinet, Utilisateur, UtilisateurCabinet
from app.schemas.cabinet import (
    CHAMPS_ADMIN_GROUPE,
    CabinetPatch,
    FicheCabinet,
    ListeFichesCabinet,
)
from app.services import fiche_cabinet
from app.services.cadre_conseil import RAISONS_COMBINAISON, combinaison

router = APIRouter()

#: Les rôles de rattachement qui écrivent la fiche de leur cabinet.
ROLES_QUI_ECRIVENT_LA_FICHE = frozenset({"titulaire", "assistante"})

#: Les colonnes servies telles quelles par la fiche.
CHAMPS_LUS = tuple(
    nom for nom in FicheCabinet.model_fields
    if nom not in {"mon_role", "modifiable", "modes_remuneration",
                   "mention_sur_commissions", "fiche_der", "assureurs_plus_33_pct"}
)


def _role_dans(
    session: SessionSql, utilisateur: Utilisateur, cabinet_id: uuid.UUID
) -> str | None:
    return session.execute(
        sa.select(UtilisateurCabinet.role).where(
            UtilisateurCabinet.utilisateur_id == utilisateur.id,
            UtilisateurCabinet.cabinet_id == cabinet_id,
        )
    ).scalar_one_or_none()


def peut_ecrire_fiche(
    session: SessionSql, utilisateur: Utilisateur, cabinet_id: uuid.UUID
) -> bool:
    """Admin groupe, ou titulaire ou assistante de CE cabinet."""
    if utilisateur.role_global == "admin_groupe":
        return True
    return _role_dans(session, utilisateur, cabinet_id) in ROLES_QUI_ECRIVENT_LA_FICHE


def _fiche(session: SessionSql, cabinet: Cabinet, lecteur: Utilisateur) -> FicheCabinet:
    manques = fiche_cabinet.manquants(cabinet)
    return FicheCabinet(
        **{champ: getattr(cabinet, champ) for champ in CHAMPS_LUS},
        assureurs_plus_33_pct=list(cabinet.assureurs_plus_33_pct or []),
        # Calculés, pas lus : l'écran montre ce que le DER imprimera.
        modes_remuneration=list(fiche_cabinet.modes_remuneration(cabinet)),
        mention_sur_commissions=fiche_cabinet.mention_sur_commissions(cabinet),
        fiche_der={
            "complete": not manques,
            "manquants": [asdict(manque) for manque in manques],
        },
        mon_role=_role_dans(session, lecteur, cabinet.id),
        modifiable=peut_ecrire_fiche(session, lecteur, cabinet.id),
    )


def _cabinet_visible(
    session: SessionSql, utilisateur: Utilisateur, cabinet_id: uuid.UUID
) -> Cabinet:
    visibles = cabinets_visibles(session, utilisateur)
    cabinet = session.get(Cabinet, cabinet_id)
    if cabinet is None or (visibles is not None and cabinet.id not in visibles):
        raise introuvable("Cabinet introuvable.")
    return cabinet


@router.get("/administration/mes-cabinets", response_model=ListeFichesCabinet)
def lister_mes_cabinets(session: SessionDep, utilisateur: UtilisateurDep) -> dict:
    """Cabinets où l'appelant a un rattachement, inactifs inclus."""
    cabinets = session.execute(
        sa.select(Cabinet)
        .join(UtilisateurCabinet, UtilisateurCabinet.cabinet_id == Cabinet.id)
        .where(UtilisateurCabinet.utilisateur_id == utilisateur.id)
        .order_by(Cabinet.nom)
    ).scalars().all()
    return {"elements": [_fiche(session, c, utilisateur) for c in cabinets]}


def _exiger_periode_rcp_ordonnee(cabinet: Cabinet, champs: dict[str, Any]) -> None:
    """La garantie RCP commence avant d'expirer. Le PATCH ne porte que le
    champ modifié : l'autre borne se lit en base, et seule une date REÇUE
    déclenche le contrôle."""
    recus = {"rcp_date_debut", "rcp_date_expiration"} & champs.keys()
    if not recus:
        return
    debut = champs.get("rcp_date_debut", cabinet.rcp_date_debut)
    fin = champs.get("rcp_date_expiration", cabinet.rcp_date_expiration)
    if debut is None or fin is None or debut <= fin:
        return
    raisons = {
        "rcp_date_debut": "doit précéder la date d'expiration.",
        "rcp_date_expiration": "doit suivre le début de la garantie.",
    }
    raise ErreurApi(
        "champs_invalides",
        "La garantie RCP doit commencer avant d'expirer.",
        422,
        {champ: raisons[champ] for champ in sorted(recus)},
    )


def _exiger_niveau_coherent(cabinet: Cabinet, champs: dict[str, Any]) -> None:
    """La matrice catégorie x niveau (`cadre_conseil.combinaison`) : le niveau
    de conseil 3 n'existe qu'en catégorie c, et la catégorie c au niveau 1 est
    incohérente. Seule une moitié REÇUE déclenche le contrôle."""
    recus = {"categorie_courtier", "niveau_conseil"} & champs.keys()
    if not recus:
        return
    categorie = champs.get("categorie_courtier", cabinet.categorie_courtier)
    niveau = champs.get("niveau_conseil", cabinet.niveau_conseil)
    etat = combinaison(categorie, niveau)
    if etat == "exclu":
        raisons = {
            "niveau_conseil": "le niveau 3 est réservé à la catégorie c.",
            "categorie_courtier": "seule la catégorie c admet le niveau de conseil 3.",
        }
    elif etat == "incoherent":
        raisons = {
            "niveau_conseil": "la catégorie c suppose le niveau de conseil 2 ou 3.",
            "categorie_courtier": "la catégorie c n'admet pas le niveau de conseil 1.",
        }
    else:
        return
    raise ErreurApi(
        "champs_invalides",
        RAISONS_COMBINAISON[etat],
        422,
        {champ: raisons[champ] for champ in sorted(recus)},
    )


def _exiger_statut_coherent(cabinet: Cabinet, champs: dict[str, Any]) -> None:
    """Les règles du statut (`fiche_cabinet.refus_statut`), même juge que la
    déclaration d'agréments, sur le RÉSULTAT : la fiche en base complétée de
    ce que le PATCH reçoit. Seul un champ REÇU qui y prend part (l'agrément
    COA, l'encaissement de fonds) déclenche le contrôle, et « au moins CIF
    ou COA » ne se juge que sur l'agrément COA reçu : un cabinet qui n'a pas
    encore déclaré ses statuts (ni CIF ni COA, il vaut courtier) garde sa
    fiche modifiable."""
    if not {"agrement_coa", "encaisse_des_fonds"} & champs.keys():
        return
    refus = fiche_cabinet.refus_statut(
        cabinet.agrement_cif,
        champs.get("agrement_coa", cabinet.agrement_coa),
        champs.get("encaisse_des_fonds", cabinet.encaisse_des_fonds),
        champ_statut="agrement_coa",
        exiger_un_statut="agrement_coa" in champs,
    )
    if refus:
        raise ErreurApi(
            "champs_invalides", "Déclaration d'agréments incohérente.", 422, refus
        )


@router.patch("/administration/cabinets/{cabinet_id}", response_model=FicheCabinet)
def modifier_cabinet(
    cabinet_id: uuid.UUID,
    corps: CabinetPatch,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> FicheCabinet:
    champs = corps.model_dump(exclude_unset=True)
    # La garde tranche avant toute lecture de la cible : qui n'écrit la fiche
    # d'aucun cabinet reçoit 403, que le cabinet existe ou non.
    if not peut_ecrire_fiche(session, utilisateur, cabinet_id):
        raise ErreurApi(
            "acces_interdit",
            "Opération réservée à l'administrateur du groupe, au titulaire et à "
            "l'assistante du cabinet.",
            403,
        )
    if utilisateur.role_global != "admin_groupe":
        reserves = sorted(CHAMPS_ADMIN_GROUPE & champs.keys())
        if reserves:
            raise ErreurApi(
                "acces_interdit",
                f"{', '.join(reserves)} : champ réservé à l'administrateur du groupe.",
                403,
                {champ: "réservé à l'administrateur du groupe" for champ in reserves},
            )
    cabinet = _cabinet_visible(session, utilisateur, cabinet_id)
    refuser_nuls(
        champs,
        (
            "nom", "statut", "agrement_coa", "agrement_carte_t",
            "evaluation_periodique_souscrite", "assureurs_plus_33_pct",
            "encaisse_des_fonds", "modes_remuneration", "percoit_sur_commissions",
            "rto_bareme",
        ),
    )
    _exiger_periode_rcp_ordonnee(cabinet, champs)
    _exiger_niveau_coherent(cabinet, champs)
    _exiger_statut_coherent(cabinet, champs)
    if any(
        champ in champs and champs[champ] != getattr(cabinet, champ)
        for champ in fiche_cabinet.CHAMPS_STATUT
    ):
        cabinet.statuts_modifies_le = datetime.now(timezone.utc)
    for champ, valeur in champs.items():
        setattr(cabinet, champ, valeur)
    session.commit()
    session.refresh(cabinet)
    return _fiche(session, cabinet, utilisateur)
