"""Recherche « Prénom Nom » sur les listes de personnes.

« Géraldine Vasseur », « vasseur géraldine », « Michael BRUN » doivent
trouver : cherché comme UNE sous-chaîne d'une seule colonne, le motif entier
ne trouverait personne, aucune colonne ne portant à la fois le prénom et le
nom. Un CGP tape le nom complet de son client.

Chaque mot doit trouver sur l'une des colonnes (nom, prénom,
e-mail), et tous les mots doivent trouver.

Personnages du roster fictif fermé : Basile AUBERT, Agnes COLIN.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import (
    make_lead,
    make_prospect_avec_opportunite,
)

MOTIFS_QUI_TROUVENT = ("Basile Aubert", "aubert basile", "BASILE   AUBERT", "Aubert")


@pytest.mark.parametrize("motif", MOTIFS_QUI_TROUVENT)
def test_les_prospects_trouvent_le_nom_complet(
    session: SessionSql, client: TestClient, motif: str
) -> None:
    basile, _ = make_prospect_avec_opportunite(session, nom="AUBERT", prenom="Basile")

    elements = client.get("/api/v1/prospects", params={"recherche": motif}).json()[
        "elements"
    ]

    assert str(basile.id) in [e["id"] for e in elements], motif


def test_tous_les_mots_doivent_trouver(
    session: SessionSql, client: TestClient
) -> None:
    """Chaque mot élargit les colonnes, pas la liste : « Basile Colin » ne
    rend ni Basile AUBERT ni Agnes COLIN."""
    basile, _ = make_prospect_avec_opportunite(session, nom="AUBERT", prenom="Basile")
    agnes, _ = make_prospect_avec_opportunite(session, nom="COLIN", prenom="Agnes")

    corps = client.get("/api/v1/prospects", params={"recherche": "Basile Colin"}).json()

    rendus = {e["id"] for e in corps["elements"]}
    assert str(basile.id) not in rendus and str(agnes.id) not in rendus


# --- Les autres recherches de personnes ---------------------------------
#
# Les Leads et la recherche globale (Cmd+K) suivent la même règle : « Roger
# DUMAS » trouve.


@pytest.mark.parametrize("motif", MOTIFS_QUI_TROUVENT)
def test_les_leads_trouvent_le_nom_complet(
    session: SessionSql, client: TestClient, motif: str
) -> None:
    basile = make_lead(session, nom="AUBERT", prenom="Basile")

    elements = client.get("/api/v1/leads", params={"recherche": motif}).json()[
        "elements"
    ]

    assert str(basile.id) in [e["id"] for e in elements], motif


@pytest.mark.parametrize("motif", MOTIFS_QUI_TROUVENT)
def test_la_recherche_globale_trouve_le_nom_complet(
    session: SessionSql, client: TestClient, motif: str
) -> None:
    basile = make_lead(session, nom="AUBERT", prenom="Basile")

    elements = client.get("/api/v1/crm/recherche", params={"q": motif}).json()[
        "elements"
    ]

    assert str(basile.id) in [e["id"] for e in elements], motif


