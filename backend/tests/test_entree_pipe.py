"""Faire entrer dans le pipe une personne qui n'y a jamais été.

Un foyer ou une société créés arrivent dans Prospects hors pipe. Depuis
hors-pipe, le conseiller les met dans le pipe directement avec un R-1, R0
ou R1.

Un conjoint créé depuis un foyer et une société créée depuis une fiche
entrent volontairement SANS opportunité : ce sont des contacts, pas des
affaires. Le jour où le conseiller décide de les travailler, il n'avait
aucun geste pour le dire.

DISTINCT DE LA RÉACTIVATION, qui annule une SORTIE : ici il n'y a
rien à annuler, l'opportunité n'a jamais existé.
"""

import uuid
from datetime import date

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import RendezVous
from app.models.crm import Opportunite
from tests.factories import make_personne, make_prospect_avec_opportunite


def _entrer(client: TestClient, personne_id: uuid.UUID, **corps):
    return client.post(
        f"/api/v1/prospects/{personne_id}/entree-pipe",
        json={"etape": "r0", **corps},
    )


def test_une_personne_hors_pipe_y_entre_a_l_etape_choisie(
    session: SessionSql, client: TestClient
) -> None:
    """Le cas vécu : un conjoint ou une société, sans opportunité."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _entrer(client, personne.id, etape="r1")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etape"] == "r1"
    opportunite = session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == personne.id)
    ).scalar_one()
    assert opportunite.statut == "en_cours"


def test_la_date_est_facultative(
    session: SessionSql, client: TestClient
) -> None:
    """On range une personne à son étape sans forcément savoir quand on la
    reverra. Exiger une date obligerait à en inventer une, et une date
    inventée arme des relances que personne n'a voulues."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _entrer(client, personne.id)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["date_prochain_rdv"] is None
    # Aucun rendez-vous programmé sans date. Borné à la personne du test : la
    # base de développement porte les rendez-vous du seed de démonstration.
    assert (
        session.execute(
            sa.select(RendezVous.id)
            .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
            .where(Opportunite.personne_id == personne.id)
        ).first()
        is None
    )


def test_avec_une_date_le_rendez_vous_est_cree(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _entrer(
        client, personne.id, etape="r0", date_rdv="2026-09-15", heure_rdv="14:30",
    )

    assert reponse.status_code == 200, reponse.text
    rdv = session.execute(
        sa.select(RendezVous)
        .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
        .where(Opportunite.personne_id == personne.id)
    ).scalar_one()
    assert rdv.date_prevue == date(2026, 9, 15)
    # Le type du rendez-vous suit l'étape visée.
    assert rdv.type == "bilan_patrimonial"


def test_une_personne_deja_dans_le_pipe_est_refusee(
    session: SessionSql, client: TestClient
) -> None:
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert")

    reponse = _entrer(client, personne.id)

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "deja_dans_le_pipe"


def test_une_opportunite_PERDUE_se_reactive_et_ne_se_recree_pas(
    session: SessionSql, client: TestClient
) -> None:
    """La frontière avec la réactivation, et elle compte : recréer une opportunité
    laisserait deux lignes coexister et l'historique de la perte serait
    perdu. Le message dit où aller."""
    personne, _ = make_prospect_avec_opportunite(
        session, nom="Lambert", statut_opportunite="perdue"
    )

    reponse = _entrer(client, personne.id)

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "deja_dans_le_pipe"
    assert "réactivation" in reponse.json()["erreur"]["message"]


def test_hors_perimetre_404(client: TestClient) -> None:
    assert _entrer(client, uuid.uuid4()).status_code == 404


