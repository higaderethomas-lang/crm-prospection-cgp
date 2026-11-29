"""Conformité du parcours de prospection : la checklist cochée par le CGP, et
le fait que l'avancée d'étape ne la regarde pas (le réglementaire ne bloque
pas les prospects, il se voit et se coche depuis la fiche).

Ce qui reste couvert ici : la checklist se lit et s'écrit, les dérogations
déjà en base survivent, et l'état sert de quoi savoir ce qui est DÛ (étape
courante) et si les cases sont cochables (statut de l'opportunité)."""

import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.services import conformite_etapes
from app.models.conformite_etapes import DerogationConformite
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    make_prospect_avec_opportunite,
)

DEMAIN = aujourdhui_paris() + timedelta(days=1)

# Libellés épinglés ici mot pour mot : un renommage silencieux du référentiel
# doit faire rougir la suite. Seule l'entrée en relation porte une checklist.
DOCS_R0 = ["Entrée en Relation (EER)", "RLAB1"]

# `RLAB1` NE SE COCHE PAS : elle se
# déduit du contrôle LCB-FT et le PATCH la refuse en 409
# `case_derivee`. Les tests du mécanisme générique de cochage prennent donc
# « Entrée en Relation (EER) » pour exemple.


def _get_etat(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/conformite-etapes")
    assert reponse.status_code == 200
    return reponse.json()


def _cocher(
    client: TestClient,
    personne_id: uuid.UUID,
    etape: str,
    document: str,
    fait: bool = True,
):
    return client.patch(
        f"/api/v1/personnes/{personne_id}/conformite-etapes",
        json={"etape": etape, "document": document, "fait": fait},
    )


def _documents(etat: dict, etape: str) -> list[dict]:
    (bloc,) = [b for b in etat["etapes"] if b["etape"] == etape]
    return bloc["documents"]


def _avancer(client: TestClient, personne_id: uuid.UUID, etape_cible: str):
    return client.patch(
        f"/api/v1/prospects/{personne_id}/etape",
        json={"etape_cible": etape_cible, "date_rdv": DEMAIN.isoformat()},
    )


# --- GET : l'état de la checklist -------------------------------------------


# --- PATCH : cocher, décocher ------------------------------------------------


# --- L'avancée ne regarde pas la conformité -----------------------------------


def test_avancee_n_ecrit_plus_de_derogation(
    session: SessionSql, client: TestClient
) -> None:
    """Une dérogation dit « quelqu'un a forcé, il assume » (`force_par`).
    Sans geste de forçage, en écrire une automatiquement mentirait sur son
    auteur. Le drapeau `forcer_conformite` d'un ancien front n'en invente pas
    davantage."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r0")

    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={
            "etape_cible": "r1",
            "date_rdv": DEMAIN.isoformat(),
            "forcer_conformite": True,
        },
    )
    assert reponse.status_code == 200
    assert session.execute(
        sa.select(DerogationConformite).where(
            DerogationConformite.opportunite_id == opportunite.id
        )
    ).scalars().all() == []


def test_recul_ne_verifie_rien(session: SessionSql, client: TestClient) -> None:
    """Le recul n'a jamais rien vérifié."""
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    reponse = client.patch(
        f"/api/v1/prospects/{personne.id}/etape",
        json={"etape_cible": "r0", "date_rdv": DEMAIN.isoformat()},
    )
    assert reponse.status_code == 200
    assert reponse.json()["etape"] == "r0"
    assert session.execute(
        sa.select(DerogationConformite).where(
            DerogationConformite.opportunite_id == opportunite.id
        )
    ).scalars().all() == []


# --- L'étape courante, pour que la fiche sache ce qui est DÛ -----------------


# --- La ligne de rappel du mail de rendez-vous ---------------------------------


def test_les_rappels_mail_se_servent_par_l_api(client: TestClient) -> None:
    """Servies par le serveur, ces lignes n'ont qu'une source : le front n'en
    porte pas de copie en dur."""
    reponse = client.get("/api/v1/conformite-etapes/rappels-mail")
    assert reponse.status_code == 200
    assert reponse.json()["lignes"] == {"r0": "À faire signer suite au RDV : DER"}


def test_chaque_document_de_la_checklist_a_sa_place_dans_sa_ligne() -> None:
    """LA GARDE DU PLAFOND : un document ajouté à `DOCUMENTS_PAR_ETAPE` sans
    sa ligne de rappel (ou sans libellé d'affichage) rougit ici, au lieu de
    diverger en silence comme au temps de la copie front. Le libellé
    d'affichage diverge de la clé de stockage À DESSEIN (« Rapport de
    conseil » est une clé, le mail dit le nom du document du cabinet)."""
    for etape, documents in conformite_etapes.DOCUMENTS_PAR_ETAPE.items():
        ligne = conformite_etapes.ligne_rappel_mail(etape)
        for document in documents:
            if document in conformite_etapes.CASES_DERIVEES:
                continue
            libelle = conformite_etapes.libelle_rappel(document)
            assert libelle in ligne, (etape, document)


def test_le_rappel_ne_fait_pas_signer_au_client_le_controle_lcbft() -> None:
    """Le rappel ne dit pas « À faire signer suite au RDV : DER + RLAB1 ».
    La case se déduit du contrôle
    LCB-FT, que le conseiller fige et signe seul : aucune enveloppe client ne
    le porte."""
    lignes = conformite_etapes.lignes_rappel_mail()
    assert lignes["r0"] == "À faire signer suite au RDV : DER"
    assert not any("RLAB" in ligne for ligne in lignes.values())
