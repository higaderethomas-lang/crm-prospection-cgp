"""Socle des tests : un réseau, un cabinet et un utilisateur fixes.

`assurer_socle_dev` crée ce qui manque sans commiter : chaque test l'appelle
dans sa transaction annulée (`tests/conftest.py`). L'utilisateur est titulaire
du cabinet ; c'est lui qui signe les jetons de la fixture `client`.
"""

import uuid

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet

EMAIL_UTILISATEUR_DEV = "dev@exemple.fr"

ID_RESEAU_DEV = uuid.UUID("00000000-0000-4000-8000-000000000001")
ID_CABINET_DEV = uuid.UUID("00000000-0000-4000-8000-000000000002")
ID_UTILISATEUR_DEV = uuid.UUID("00000000-0000-4000-8000-000000000003")


def assurer_socle_dev(session: SessionSql) -> Utilisateur:
    utilisateur = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    if utilisateur is None:
        utilisateur = Utilisateur(
            id=ID_UTILISATEUR_DEV,
            email=EMAIL_UTILISATEUR_DEV,
            nom="Développement",
            prenom="Compte",
            statut_contractuel="salarie",
        )
        session.add(utilisateur)
    if session.get(Reseau, ID_RESEAU_DEV) is None:
        session.add(Reseau(id=ID_RESEAU_DEV, nom="Réseau de développement"))
    if session.get(Cabinet, ID_CABINET_DEV) is None:
        session.add(
            Cabinet(
                id=ID_CABINET_DEV,
                nom="Cabinet de développement",
                reseau_id=ID_RESEAU_DEV,
                titulaire_id=ID_UTILISATEUR_DEV,
                agrement_coa=True,
            )
        )
    if session.get(UtilisateurCabinet, (ID_UTILISATEUR_DEV, ID_CABINET_DEV)) is None:
        session.add(
            UtilisateurCabinet(
                utilisateur_id=ID_UTILISATEUR_DEV,
                cabinet_id=ID_CABINET_DEV,
                role="titulaire",
            )
        )
    session.flush()
    return utilisateur
