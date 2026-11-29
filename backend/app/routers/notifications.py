"""Cloche de notifications de l'utilisateur connecté (alertes d'échéance de la
conformité du cabinet). Une notification d'un autre utilisateur est introuvable (404), jamais
interdite."""

import uuid
from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import introuvable
from app.models.notification import Notification

router = APIRouter()

LIMITE = 50


def _visibles(requete):
    return requete


def _non_lues(session, utilisateur_id: uuid.UUID) -> int:
    return session.execute(
        _visibles(
            sa.select(sa.func.count())
            .select_from(Notification)
            .where(Notification.utilisateur_id == utilisateur_id, Notification.lue_le.is_(None))
        )
    ).scalar_one()


@router.get("/notifications")
def lister_notifications(
    session: SessionDep, utilisateur: UtilisateurDep, non_lues: bool = False
) -> dict[str, Any]:
    requete = _visibles(
        sa.select(Notification).where(Notification.utilisateur_id == utilisateur.id)
    )
    if non_lues:
        requete = requete.where(Notification.lue_le.is_(None))
    lignes = session.execute(
        requete.order_by(Notification.created_at.desc(), Notification.id).limit(LIMITE)
    ).scalars()
    return {
        "elements": [
            {
                "id": n.id,
                "type": n.type,
                "titre": n.titre,
                "corps": n.corps,
                "lien": n.lien,
                "created_at": n.created_at,
                "lue_le": n.lue_le,
            }
            for n in lignes
        ],
        "non_lues": _non_lues(session, utilisateur.id),
    }


@router.post("/notifications/tout-lu")
def tout_lu(session: SessionDep, utilisateur: UtilisateurDep) -> dict[str, Any]:
    session.execute(
        sa.update(Notification)
        .where(Notification.utilisateur_id == utilisateur.id, Notification.lue_le.is_(None))
        .values(lue_le=datetime.now(timezone.utc))
    )
    session.commit()
    return {"non_lues": 0}


@router.post("/notifications/{notification_id}/lue")
def marquer_lue(
    session: SessionDep, utilisateur: UtilisateurDep, notification_id: uuid.UUID
) -> dict[str, Any]:
    n = session.get(Notification, notification_id)
    if n is None or n.utilisateur_id != utilisateur.id:
        raise introuvable("Notification introuvable.")
    if n.lue_le is None:
        n.lue_le = datetime.now(timezone.utc)
        session.commit()
    return {"non_lues": _non_lues(session, utilisateur.id)}
