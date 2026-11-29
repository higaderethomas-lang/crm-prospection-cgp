"""Régulation d'admission des requêtes `/api`.

Sans elle, dix pages ouvertes en même temps (cent requêtes) rendent 80 % de
500 pendant 30 à 60 s, et l'API ne se rétablit qu'à la fin de la rafale.
Piles des fils à l'appui : FastAPI fait changer de fil une
requête synchrone plusieurs fois (authentification, endpoint, sérialisation,
clôture de la session) et elle garde sa connexion entre deux fils. Les 40 fils
d'anyio attendaient une connexion, les 15 connexions attendaient un fil.
"""
import asyncio

import pytest

from app.admission import AdmissionRequetes


def _application(compteur: dict[str, int]):
    async def application(scope, recevoir, envoyer) -> None:
        compteur["en_cours"] += 1
        compteur["max"] = max(compteur["max"], compteur["en_cours"])
        await asyncio.sleep(0.01)
        compteur["en_cours"] -= 1
        await envoyer({"type": "http.response.start", "status": 200, "headers": []})
        await envoyer({"type": "http.response.body", "body": b""})

    return application


async def _rafale(app, chemin: str, n: int) -> None:
    async def recevoir():
        return {"type": "http.request", "body": b""}

    async def envoyer(message):
        return None

    scope = {"type": "http", "path": chemin, "method": "GET", "headers": []}
    await asyncio.gather(*(app(dict(scope), recevoir, envoyer) for _ in range(n)))


def test_jamais_plus_de_requetes_api_en_cours_que_la_limite() -> None:
    compteur = {"en_cours": 0, "max": 0}
    app = AdmissionRequetes(_application(compteur), limite=4)
    asyncio.run(_rafale(app, "/api/v1/moi", 50))
    assert compteur["max"] == 4
    assert compteur["en_cours"] == 0


def test_les_routes_hors_api_ne_sont_pas_freinees() -> None:
    """`/health` sert le healthcheck du conteneur : il ne doit jamais faire la
    queue derrière une rafale."""
    compteur = {"en_cours": 0, "max": 0}
    app = AdmissionRequetes(_application(compteur), limite=4)
    asyncio.run(_rafale(app, "/health", 20))
    assert compteur["max"] == 20


def test_une_requete_en_erreur_rend_sa_place() -> None:
    async def en_erreur(scope, recevoir, envoyer) -> None:
        raise RuntimeError("panne simulée")

    app = AdmissionRequetes(en_erreur, limite=1)

    async def deux_fois() -> None:
        for _ in range(2):
            with pytest.raises(RuntimeError):
                await app({"type": "http", "path": "/api/v1/moi"}, None, None)

    asyncio.run(asyncio.wait_for(deux_fois(), timeout=2))


def test_la_limite_laisse_de_la_marge_au_pool() -> None:
    """La limite reste sous la capacité du pool : une requête admise a
    toujours une connexion, et les tâches de fond qui ouvrent leur propre
    session (OCR d'une pièce, verrou de collecte) en trouvent encore une."""
    from app.admission import LIMITE_PAR_DEFAUT
    from app.db import moteur

    capacite = moteur.pool.size() + moteur.pool._max_overflow
    assert 0 < LIMITE_PAR_DEFAUT < capacite
