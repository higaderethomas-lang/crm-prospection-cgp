from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages

# Noms de contraintes déterministes : sans cette convention, Alembic génère des
# noms illisibles et un `alter` ultérieur ne sait plus quoi cibler.
CONVENTION_DE_NOMMAGE = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=CONVENTION_DE_NOMMAGE)


HOTES_LOCAUX = {"localhost", "127.0.0.1", "::1"}


def base_locale() -> bool:
    """`DATABASE_URL` vise-t-elle le poste de développement ? Lu par
    `exiger_base_locale`, la garde des seeds."""
    return make_url(reglages.database_url).host in HOTES_LOCAUX


def _connect_args() -> dict[str, str]:
    """Options de connexion psycopg : fuseau forcé à UTC, pour que les
    `timestamptz` sortent en UTC quel que soit le réglage du serveur."""
    return {"options": "-c timezone=UTC"}


OPTIONS_DU_POOL = {"pool_pre_ping": True, "pool_recycle": 1800}


moteur = create_engine(
    reglages.database_url,
    connect_args=_connect_args(),
    # `StatementError.__str__` concatène `[parameters: ...]` dans les stacks :
    # sans ça, une trace de 500 journalisée mettrait des données patrimoniales
    # sur stdout.
    hide_parameters=True,
    **OPTIONS_DU_POOL,
)
Session = sessionmaker(bind=moteur)


def obtenir_session() -> Iterator[SessionSql]:
    """Session de requête. Les tests la remplacent par une session liée à une
    transaction annulée en fin de test (`tests/conftest.py`)."""
    with Session() as session:
        yield session


# Raccourci d'annotation pour les routeurs : `session: SessionDep`.
SessionDep = Annotated[SessionSql, Depends(obtenir_session)]


def exiger_base_locale() -> None:
    """Garde-fou du seed (`app/seed_demo.py`) : il pose
    des données fictives, sa seule cible légitime est le poste de
    développement. Sans cette garde, une `DATABASE_URL` distante dans un `.env`
    suffit à injecter de faux conseillers dans la base servie aux utilisateurs.

    `SEED_CIBLE_DISTANTE=1` lève la garde, à ses risques.
    """
    if base_locale():
        return
    hote = make_url(reglages.database_url).host
    if reglages.seed_cible_distante:
        print(f"[ATTENTION] seed sur la base distante {hote} (SEED_CIBLE_DISTANTE actif).")
        return
    raise SystemExit(
        f"Seed refusé : DATABASE_URL vise {hote}, pas la base locale. Le seed "
        "ne peuple que le poste de développement. Cible distante assumée : "
        "SEED_CIBLE_DISTANTE=1."
    )
