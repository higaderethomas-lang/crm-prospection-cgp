"""Les listes du CRM nomment comme la fiche.

Foyer : la fiche titre « Géraldine et Pierre VASSEUR » (`libelleFoyer`), la
liste Prospects disait « Géraldine VASSEUR ». La liste et le kanban servent désormais les
membres du foyer (`membres_foyer`), dans l'ordre du foyer, que l'écran nomme
avec la même fonction que la fiche. Mêmes conditions que le titre de la
fiche : au moins deux membres visibles et aucun choix de bilan en attente.

Société : la colonne « Dirigeant » des leads portait des raisons sociales. Le
mapping de l'import est juste (« Dirigeant nom » -> nom, « Raison sociale » ->
entreprise) ; ce sont des leads PERSONNES MORALES (jeu de démonstration), que la liste
ne distinguait pas. La liste sert donc `nature`.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import (
    make_foyer, make_lead, make_personne, make_prospect_avec_opportunite,
)
import pytest

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")


def _ligne(elements: list[dict], nom: str) -> dict:
    return next(e for e in elements if e["nom"] == nom)


def test_la_liste_sert_les_membres_du_foyer_dans_son_ordre(
    session: SessionSql, client: TestClient
) -> None:
    porteuse, _ = make_prospect_avec_opportunite(session, nom="Vasseur", prenom="Géraldine")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="prospect")
    foyer = make_foyer(session, porteuse, conjoint)
    foyer.premier_membre_id = porteuse.id
    session.flush()

    elements = client.get("/api/v1/prospects?actifs=true").json()["elements"]

    assert _ligne(elements, "VASSEUR")["membres_foyer"] == [
        {"prenom": "Géraldine", "nom": "VASSEUR"},
        {"prenom": "Pierre", "nom": "VASSEUR"},
    ]


def test_le_premier_membre_du_foyer_ouvre_la_liste_meme_s_il_est_le_conjoint(
    session: SessionSql, client: TestClient
) -> None:
    porteuse, _ = make_prospect_avec_opportunite(session, nom="Vasseur", prenom="Géraldine")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre", statut="prospect")
    foyer = make_foyer(session, porteuse, conjoint)
    foyer.premier_membre_id = conjoint.id
    session.flush()

    elements = client.get("/api/v1/prospects?actifs=true").json()["elements"]

    assert [m["prenom"] for m in _ligne(elements, "VASSEUR")["membres_foyer"]] == [
        "Pierre", "Géraldine",
    ]


def test_une_personne_seule_n_a_pas_de_membres_de_foyer(
    session: SessionSql, client: TestClient
) -> None:
    make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")

    elements = client.get("/api/v1/prospects?actifs=true").json()["elements"]

    assert _ligne(elements, "LAMBERT")["membres_foyer"] == []


def test_la_liste_des_leads_sert_la_nature(
    session: SessionSql, client: TestClient
) -> None:
    make_lead(session, nom="Lambert", prenom="Pascal")
    societe = make_lead(session, nom="Bonnet", prenom=None)
    societe.nature = "morale"
    session.flush()

    elements = client.get("/api/v1/leads").json()["elements"]

    assert {e["nom"]: e["nature"] for e in elements} == {
        "LAMBERT": "physique",
        societe.nom: "morale",
    }
