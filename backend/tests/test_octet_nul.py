"""Un octet nul dans le corps est une entrée invalide, pas une panne.

Postgres refuse `\\x00` dans une colonne `text`, et `\\u0000` dans une colonne
JSON. L'exception ne se traduisait nulle part : dix routes d'écriture du
périmètre financier rendaient 500 « Erreur interne du serveur » sur un
caractère qui arrive tout seul d'un copier-coller depuis un PDF ou d'un export
d'assureur mal encodé. Le conseiller ne savait pas quoi nettoyer.

Le gestionnaire vit dans `app/main.py` et vaut pour toute l'API : ces tests
tiennent les deux chemins (colonne texte, colonne JSON) et la frontière, qui
est la partie fragile - une erreur venue de Postgres, et non du pilote, doit
rester un 500.
"""

import uuid

import psycopg
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.main import SQLSTATE_CARACTERE_INTRADUISIBLE, _valeur_intransmissible
from app.models.crm import Personne

NUL = "Durand\x00Cie"


def test_octet_nul_dans_une_colonne_texte_rend_422(
    session: SessionSql, client: TestClient
) -> None:
    """Le nom d'un lead : refusé AU SCHÉMA (`SansOctetNul`, `schemas/texte.py`).
    C'est pydantic qui refuse, AVANT la base, et l'erreur nomme le champ.
    Deux promesses : 422, et rien n'entre."""
    suffixe = uuid.uuid4().hex[:8]
    reponse = client.post("/api/v1/leads", json={"nom": f"{NUL} {suffixe}"})
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"
    details = reponse.json()["erreur"].get("details", {})
    assert "nom" in str(details)
    assert "octet nul" in str(details)
    reste = session.execute(
        sa.select(sa.func.count()).select_from(Personne).where(Personne.nom.contains(suffixe))
    ).scalar_one()
    assert reste == 0


@pytest.mark.anyio
async def test_le_sqlstate_22p05_est_traduit_en_422() -> None:
    """La branche `22P05` du filet, en unitaire : Postgres a répondu, mais
    pour dire qu'un caractère du corps n'est pas convertible (`\\u0000` dans
    une colonne JSON). Le gestionnaire la traduit en 422, il ne la relève
    pas. Couverture unitaire : les alias armés interceptent le chemin HTTP
    (test précédent)."""
    faute = sa.exc.DataError(
        "insert ...",
        {},
        psycopg.errors.UntranslatableCharacter("unsupported Unicode escape"),
    )
    assert faute.orig.sqlstate == SQLSTATE_CARACTERE_INTRADUISIBLE
    reponse = await _valeur_intransmissible(None, faute)  # type: ignore[arg-type]
    assert reponse.status_code == 422


@pytest.mark.anyio
async def test_une_erreur_de_donnee_venue_de_postgres_reste_un_500() -> None:
    """La frontière, et c'est elle qui compte.

    Une division par zéro en SQL est aussi une `DataError`, mais elle porte un
    `sqlstate` : Postgres a répondu, donc c'est notre requête qui est fautive.
    La traduire en 422 accuserait l'appelant d'un défaut du serveur et
    masquerait la trace.
    """
    faute = sa.exc.DataError(
        "select 1/0", {}, psycopg.errors.DivisionByZero("division by zero")
    )
    assert faute.orig.sqlstate == "22012" != SQLSTATE_CARACTERE_INTRADUISIBLE

    with pytest.raises(sa.exc.DataError):
        await _valeur_intransmissible(None, faute)  # type: ignore[arg-type]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
