"""Les assureurs avec lesquels un cabinet travaille.

Référentiel minimal, PAR CABINET (table `assureur`) : un nom et un état
actif. Il sert deux lectures :

- la liste du DER des catégories a et b (les entreprises d'assurance avec
  lesquelles le cabinet travaille) et sa ligne de conformité « Assureurs au
  périmètre » ;
- les conventions partenaires de la conformité du cabinet, une par
  assureur actif.

Aucune gamme ni produit : l'application n'en porte pas.
"""

import unicodedata
import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.conformite_cabinet import Assureur


def cle_de_nom(nom: str) -> str:
    """Le nom comparé sans casse, sans accents et sans espaces superflus :
    « Assur Exemple » et « assur  exemple » sont le même assureur."""
    decompose = unicodedata.normalize("NFD", nom.casefold())
    return " ".join("".join(c for c in decompose if not unicodedata.combining(c)).split())


def assureurs_actifs(session: SessionSql, cabinet_id: uuid.UUID) -> list[Assureur]:
    """Les assureurs actifs du cabinet, par ordre alphabétique."""
    return list(
        session.execute(
            sa.select(Assureur)
            .where(Assureur.cabinet_id == cabinet_id, Assureur.actif.is_(True))
            .order_by(sa.func.lower(Assureur.nom), Assureur.id)
        ).scalars()
    )


def nb_assureurs_actifs(session: SessionSql, cabinet_id: uuid.UUID) -> int:
    return session.execute(
        sa.select(sa.func.count(Assureur.id)).where(
            Assureur.cabinet_id == cabinet_id, Assureur.actif.is_(True)
        )
    ).scalar_one()
