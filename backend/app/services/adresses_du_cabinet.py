"""Une adresse du cabinet n'est jamais l'adresse d'un client.

Une adresse du cabinet saisie sur une fiche d'essai attirerait les mails de
clients et leurs pièces dans la fiche, le rapprochement des mails lisant
l'adresse comme celle du client.

Une seule définition de « l'adresse du cabinet », lue par trois gardes : le
refus à l'écriture de `personne.email` (422 `email_adresse_du_cabinet`), le
refus à la signature (`enveloppe_signature`, 422
`signataire_adresse_du_cabinet`) et le dernier filet de l'envoi
(`envoyer_emails` : un mail destiné au client vers une de ces adresses passe
`annule`). L'import des leads l'écarte sans refuser (`routers/leads`).

Limite connue : ni le domaine du cabinet ni les boîtes Google connectées
(`CompteGoogle.adresse`) n'entrent dans l'ensemble.
Plafond : une boîte d'envoi différente de l'identifiant du conseiller passe.
Évolution possible : `CompteGoogle.adresse` des utilisateurs du cabinet dans le même
ensemble.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.organisation import Cabinet, Utilisateur, UtilisateurCabinet
from app.services.doublons import cle_email

MESSAGE_REFUS = (
    "Cette adresse e-mail est celle du cabinet, pas celle de la personne : "
    "saisissez l'adresse personnelle du client."
)


def adresses_du_cabinet(session: SessionSql, cabinet_id: uuid.UUID | None) -> frozenset[str]:
    """Les adresses du cabinet, en clé de comparaison : celles de ses
    utilisateurs ACTIFS, son adresse de contact (`Cabinet.email`) et celle de
    ses réclamations quand elle est renseignée. Vide sans cabinet."""
    if cabinet_id is None:
        return frozenset()
    adresses = set(
        session.execute(
            sa.select(Utilisateur.email)
            .join(UtilisateurCabinet, UtilisateurCabinet.utilisateur_id == Utilisateur.id)
            .where(UtilisateurCabinet.cabinet_id == cabinet_id, Utilisateur.actif.is_(True))
        ).scalars()
    )
    cabinet = session.get(Cabinet, cabinet_id)
    if cabinet is not None:
        adresses |= {cabinet.email, cabinet.reclamation_email}
    return frozenset(cle for a in adresses if (cle := cle_email(a)))


def est_une_adresse_du_cabinet(
    session: SessionSql, cabinet_id: uuid.UUID | None, email: str | None
) -> bool:
    cle = cle_email(email)
    return bool(cle) and cle in adresses_du_cabinet(session, cabinet_id)


def refuser_une_adresse_du_cabinet(
    session: SessionSql, cabinet_id: uuid.UUID | None, email: str | None
) -> None:
    """422 `email_adresse_du_cabinet` quand `email` est une adresse du cabinet
    de la personne. Appelée AVANT toute écriture : rien n'est enregistré."""
    if est_une_adresse_du_cabinet(session, cabinet_id, email):
        raise ErreurApi("email_adresse_du_cabinet", MESSAGE_REFUS, 422)
