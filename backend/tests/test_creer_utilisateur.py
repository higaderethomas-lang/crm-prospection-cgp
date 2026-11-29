"""Commande `python -m app.creer_utilisateur` (création et réinitialisation)."""

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.auth import verifier_mot_de_passe
from app.creer_utilisateur import creer_ou_reinitialiser
from app.models.organisation import Cabinet, UtilisateurCabinet


def test_cree_le_compte_et_son_cabinet(session: SessionSql) -> None:
    utilisateur, cree = creer_ou_reinitialiser(
        session, email="Jeanne@Exemple.fr", mot_de_passe="Mot-de-passe-1",
        prenom="Jeanne", nom="Martin", cabinet="Cabinet Martin Test",
    )
    assert cree and utilisateur.email == "jeanne@exemple.fr"
    assert verifier_mot_de_passe("Mot-de-passe-1", utilisateur.mot_de_passe_hash)
    assert utilisateur.doit_changer_mdp is False
    cabinet = session.execute(
        sa.select(Cabinet).where(Cabinet.nom == "Cabinet Martin Test")
    ).scalar_one()
    rattachement = session.get(UtilisateurCabinet, (utilisateur.id, cabinet.id))
    assert rattachement.role == "titulaire"
    assert cabinet.titulaire_id == utilisateur.id


def test_reinitialise_un_compte_existant(session: SessionSql) -> None:
    premier, _ = creer_ou_reinitialiser(
        session, email="paul@exemple.fr", mot_de_passe="Premier-mdp",
        prenom="Paul", nom="Durand",
    )
    second, cree = creer_ou_reinitialiser(
        session, email="paul@exemple.fr", mot_de_passe="Second-mdp",
        prenom="Paul", nom="Durand", provisoire=True,
    )
    assert not cree and second.id == premier.id
    assert verifier_mot_de_passe("Second-mdp", second.mot_de_passe_hash)
    assert second.doit_changer_mdp is True
    assert second.jetons_invalides_avant is not None


def test_mot_de_passe_trop_court_refuse(session: SessionSql) -> None:
    with pytest.raises(ValueError):
        creer_ou_reinitialiser(
            session, email="a@exemple.fr", mot_de_passe="court", prenom="A", nom="B"
        )
