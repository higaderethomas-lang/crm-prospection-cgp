"""Crée un compte, ou réinitialise son mot de passe s'il existe déjà.

    uv run python -m app.creer_utilisateur --email jeanne@exemple.fr \\
        --mot-de-passe 'Un-mot-de-passe-long' --prenom Jeanne --nom Martin \\
        [--cabinet "Cabinet Martin"] [--role titulaire] [--provisoire]

- Le compte est rattaché au cabinet nommé (créé s'il n'existe pas, dans le
  premier réseau venu ou un réseau « Réseau principal » créé pour lui). Sans
  `--cabinet`, il est rattaché au premier cabinet de la base, et un cabinet
  « Mon cabinet » est créé si la base n'en a aucun.
- `--provisoire` : le mot de passe est à changer à la première connexion
  (`doit_changer_mdp`), seule la route de changement est ouverte d'ici là.
- Un compte existant (même email) garde son identité : son mot de passe est
  remplacé, il est réactivé, ses sessions ouvertes sont révoquées.

C'est la seule voie de « mot de passe oublié » : pas d'envoi par mail.
"""

import argparse
import sys
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.auth import hacher_mot_de_passe
from app.db import Session
from app.models.organisation import Cabinet, Reseau, Utilisateur, UtilisateurCabinet

ROLES = ("titulaire", "conseiller", "assistante", "responsable_conformite")
LONGUEUR_MIN = 8


def _cabinet(session: SessionSql, nom: str | None) -> Cabinet:
    requete = sa.select(Cabinet).order_by(Cabinet.created_at)
    if nom:
        requete = sa.select(Cabinet).where(Cabinet.nom == nom)
    cabinet = session.execute(requete).scalars().first()
    if cabinet is not None:
        return cabinet
    reseau = session.execute(sa.select(Reseau).order_by(Reseau.created_at)).scalars().first()
    if reseau is None:
        reseau = Reseau(nom="Réseau principal")
        session.add(reseau)
        session.flush()
    cabinet = Cabinet(nom=nom or "Mon cabinet", reseau_id=reseau.id, agrement_coa=True)
    session.add(cabinet)
    session.flush()
    return cabinet


def creer_ou_reinitialiser(
    session: SessionSql,
    *,
    email: str,
    mot_de_passe: str,
    prenom: str,
    nom: str,
    cabinet: str | None = None,
    role: str = "titulaire",
    provisoire: bool = False,
) -> tuple[Utilisateur, bool]:
    """Rend `(utilisateur, cree)`. Ne commite pas."""
    if len(mot_de_passe) < LONGUEUR_MIN:
        raise ValueError(f"Mot de passe trop court ({LONGUEUR_MIN} caractères au moins).")
    if role not in ROLES:
        raise ValueError(f"Rôle inconnu : {role} (attendu : {', '.join(ROLES)}).")
    email = email.strip().lower()
    utilisateur = session.execute(
        sa.select(Utilisateur).where(sa.func.lower(Utilisateur.email) == email)
    ).scalar_one_or_none()
    cree = utilisateur is None
    if cree:
        utilisateur = Utilisateur(
            email=email, prenom=prenom, nom=nom, statut_contractuel="independant"
        )
        session.add(utilisateur)
    else:
        utilisateur.prenom, utilisateur.nom = prenom, nom
        utilisateur.actif = True
        utilisateur.jetons_invalides_avant = datetime.now(timezone.utc)
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(mot_de_passe)
    utilisateur.doit_changer_mdp = provisoire
    session.flush()

    cible = _cabinet(session, cabinet)
    rattachement = session.get(UtilisateurCabinet, (utilisateur.id, cible.id))
    if rattachement is None:
        session.add(
            UtilisateurCabinet(utilisateur_id=utilisateur.id, cabinet_id=cible.id, role=role)
        )
    else:
        rattachement.role = role
    if role == "titulaire" and cible.titulaire_id is None:
        cible.titulaire_id = utilisateur.id
    session.flush()
    return utilisateur, cree


def main(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("--email", required=True)
    analyseur.add_argument("--mot-de-passe", required=True)
    analyseur.add_argument("--prenom", required=True)
    analyseur.add_argument("--nom", required=True)
    analyseur.add_argument("--cabinet", default=None, help="Nom du cabinet de rattachement.")
    analyseur.add_argument("--role", default="titulaire", choices=ROLES)
    analyseur.add_argument(
        "--provisoire", action="store_true", help="Mot de passe à changer à la connexion."
    )
    options = analyseur.parse_args(arguments)
    with Session() as session:
        try:
            utilisateur, cree = creer_ou_reinitialiser(
                session,
                email=options.email,
                mot_de_passe=options.mot_de_passe,
                prenom=options.prenom,
                nom=options.nom,
                cabinet=options.cabinet,
                role=options.role,
                provisoire=options.provisoire,
            )
        except ValueError as erreur:
            print(f"Refus : {erreur}", file=sys.stderr)
            return 2
        session.commit()
        print(f"Compte {'créé' if cree else 'réinitialisé'} : {utilisateur.email} ({utilisateur.id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
