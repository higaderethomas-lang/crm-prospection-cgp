"""Qui pilote la conformité d'un cabinet : gardes des réglages qui engagent
tous les documents du cabinet (hypothèses du bilan, seuils LCB-FT, textes
juridiques)."""

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.organisation import UtilisateurCabinet, porte_la_conformite


def pilote_conformite(
    session: SessionSql, utilisateur, cabinet_id: uuid.UUID
) -> bool:
    """Qui PILOTE la conformité documentaire DE CE CABINET (gating de
    l'édition des textes juridiques) : un rôle groupe (admin_groupe,
    responsable_reseau) ou la responsabilité conformité de CE cabinet - le
    rôle dédié `responsable_conformite` ou son cumul booléen (migration
    0152). Scopé au cabinet, jamais « au moins un » : une assistante
    mutualisée, responsable conformité du cabinet B seulement, ne doit pas
    écrire les textes du cabinet A où elle n'est qu'assistante. Un conseiller
    ou une assistante VOIT, il ne modifie pas."""
    if utilisateur.role_global in ("admin_groupe", "responsable_reseau"):
        return True
    return bool(
        session.execute(
            sa.select(sa.func.count())
            .select_from(UtilisateurCabinet)
            .where(
                UtilisateurCabinet.utilisateur_id == utilisateur.id,
                UtilisateurCabinet.cabinet_id == cabinet_id,
                porte_la_conformite(),
            )
        ).scalar_one()
    )


def exiger_pilotage_conformite(
    session: SessionSql, utilisateur, cabinet_id: uuid.UUID
) -> None:
    """403 `acces_interdit` (même code que l'administration) :
    l'écriture des textes juridiques engage tous les documents du cabinet."""
    if not pilote_conformite(session, utilisateur, cabinet_id):
        raise ErreurApi(
            "acces_interdit",
            "La modification des textes juridiques est réservée au pilotage "
            "de la conformité de ce cabinet (rôle groupe ou responsable "
            "conformité).",
            403,
        )


def peut_regler_le_cabinet(
    session: SessionSql, utilisateur, cabinet_id: uuid.UUID
) -> bool:
    """Pilotage de la conformité de CE cabinet ou titulaire de CE cabinet.
    Sans lever : sert
    l'indicateur `modifiable` des lectures, `exiger_pilotage_ou_titulaire`
    en fait la garde des écritures."""
    if pilote_conformite(session, utilisateur, cabinet_id):
        return True
    return bool(
        session.execute(
            sa.select(sa.func.count())
            .select_from(UtilisateurCabinet)
            .where(
                UtilisateurCabinet.utilisateur_id == utilisateur.id,
                UtilisateurCabinet.cabinet_id == cabinet_id,
                UtilisateurCabinet.role == "titulaire",
            )
        ).scalar_one()
    )


def exiger_pilotage_ou_titulaire(
    session: SessionSql, utilisateur, cabinet_id: uuid.UUID
) -> None:
    """403 `acces_interdit` sauf pilotage de la conformité de CE cabinet
    (`pilote_conformite`) ou titulaire de CE cabinet (le titulaire a au moins
    les droits de ses employés). Garde des hypothèses du bilan et des seuils
    LCB-FT, qui
    engagent tous les documents du cabinet. Le titulaire se lit sur le
    rattachement, comme le rôle conformité : `cabinet.titulaire_id` n'en est
    qu'une copie. Le booléen vit dans `peut_regler_le_cabinet`."""
    if not peut_regler_le_cabinet(session, utilisateur, cabinet_id):
        raise ErreurApi(
            "acces_interdit",
            "Ce réglage engage tous les documents du cabinet : il est réservé "
            "au titulaire du cabinet et au pilotage de sa conformité (rôle "
            "groupe ou responsable conformité).",
            403,
        )
