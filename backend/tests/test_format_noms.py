"""« NOM toujours en majuscules, Prénom en minuscules avec la première
lettre en majuscule (« Prénom NOM »). Le CGP n'a pas à corriger la casse. »

Normalisé à l'enregistrement pour toute
personne PHYSIQUE (lead, prospect, client, conjoint), quelle que soit la
route ; la raison sociale d'une morale reste telle que saisie. Les noms déjà
en base ne changent pas : l'affichage les forme. Particule de tête (liste
fermée de, d', du, des) en minuscules s'il y a un mot après ; « Le » et
« La » font partie du nom.

Personnages du roster fermé : les
exemples (particules de, d', du, des, puis le, la) sont rejoués
sur des patronymes du roster, même forme.
"""

import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.services.noms import nom_famille, prenom_affiche
from app.services.personnes import nom_affichage
from tests.factories import ID_CABINET_DEV, ID_UTILISATEUR_DEV, make_lead, make_personne

#: Mêmes cas que `frontend/src/test/noms.test.ts`.
CAS_PRENOM = [
    pytest.param("jean-paul", "Jean-Paul", id="tiret"),
    pytest.param("marie claire", "Marie Claire", id="espace"),
    pytest.param("d'arc", "D'Arc", id="apostrophe"),
    pytest.param("d’arc", "D’Arc", id="apostrophe-typographique"),
    pytest.param("ZOÉ", "Zoé", id="capitales-accent"),
    pytest.param("  marie    claire ", "Marie Claire", id="espaces-multiples"),
    pytest.param("", "", id="vide"),
    pytest.param(None, "", id="nul"),
]

CAS_NOM = [
    pytest.param("Lefèvre", "LEFÈVRE", id="accent-conserve"),
    pytest.param("de bertin", "de BERTIN", id="particule-de"),
    pytest.param("DE BERTIN", "de BERTIN", id="particule-de-saisie-en-capitales"),
    pytest.param("d'arnaud", "d'ARNAUD", id="particule-d-apostrophe"),
    pytest.param("D’arnaud", "d’ARNAUD", id="particule-d-apostrophe-typographique"),
    pytest.param("du boyer", "du BOYER", id="particule-du"),
    pytest.param("des marchand", "des MARCHAND", id="particule-des"),
    pytest.param("le dumas", "LE DUMAS", id="le-fait-partie-du-nom"),
    pytest.param("la fontaine", "LA FONTAINE", id="la-fait-partie-du-nom"),
    pytest.param("de la fontaine", "de LA FONTAINE", id="de-la"),
    pytest.param("de", "DE", id="particule-seule-sans-mot-apres"),
    pytest.param("des", "DES", id="des-seul"),
    pytest.param("desmarchand", "DESMARCHAND", id="particule-collee-n-en-est-pas-une"),
    pytest.param("dupont de bertin", "DUPONT DE BERTIN", id="particule-hors-tete"),
    pytest.param("mercier-dupont", "MERCIER-DUPONT", id="tiret"),
    pytest.param("  dupont   durand ", "DUPONT DURAND", id="espaces-multiples"),
    pytest.param("", "", id="vide"),
    pytest.param(None, "", id="nul"),
]


@pytest.mark.parametrize(("saisi", "attendu"), CAS_PRENOM)
def test_prenom(saisi: str | None, attendu: str) -> None:
    assert prenom_affiche(saisi) == attendu


@pytest.mark.parametrize(("saisi", "attendu"), CAS_NOM)
def test_nom(saisi: str | None, attendu: str) -> None:
    assert nom_famille(saisi) == attendu


@pytest.mark.parametrize(("saisi", "attendu"), [c for c in CAS_NOM if c.values[0]])
def test_nom_sql_egal_au_python(session: SessionSql, saisi: str, attendu: str) -> None:
    """Les noms joints servis par SQL (`conseiller_nom`...) suivent la même
    règle que le Python et le front."""
    rendu = session.scalar(
        sa.select(nom_affichage(sa.literal("roger", sa.Text), sa.literal(saisi, sa.Text)))
    )
    assert rendu == f"Roger {attendu}"


# --- À l'enregistrement : toutes les routes, un seul point ------------------


def test_personne_physique_normalisee_a_l_insertion(session: SessionSql) -> None:
    personne = make_personne(session, nom="rochefoucauld-montmorency", prenom="MARIE-CHARLOTTE")
    session.refresh(personne)
    assert (personne.prenom, personne.nom) == ("Marie-Charlotte", "ROCHEFOUCAULD-MONTMORENCY")


def test_personne_physique_normalisee_a_la_modification(session: SessionSql) -> None:
    personne = make_personne(session, nom="Dupont", prenom="Anne")
    personne.nom = "désiré"
    personne.prenom = "rené"
    session.flush()
    session.refresh(personne)
    assert (personne.prenom, personne.nom) == ("René", "DÉSIRÉ")


def test_prenom_nul_reste_nul(session: SessionSql) -> None:
    personne = make_personne(session, nom="durand", prenom=None)
    session.refresh(personne)
    assert personne.prenom is None
    assert personne.nom == "DURAND"


def test_raison_sociale_d_une_morale_intacte(session: SessionSql) -> None:
    societe = Personne(
        cabinet_id=ID_CABINET_DEV, statut="prospect", nature="morale", nom="Manufacture Vercors"
    )
    session.add(societe)
    session.flush()
    session.refresh(societe)
    assert societe.nom == "Manufacture Vercors"
    societe.nom = "de manufacture vercors"
    session.flush()
    session.refresh(societe)
    assert societe.nom == "de manufacture vercors"


def test_creation_prospect(session: SessionSql, client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/prospects",
        json={"prenom": "hervé", "nom": "marchand", "conseiller_id": str(ID_UTILISATEUR_DEV)},
    )
    assert reponse.status_code == 201, reponse.text
    personne = session.get(Personne, uuid.UUID(reponse.json()["id"]))
    assert (personne.prenom, personne.nom) == ("Hervé", "MARCHAND")


def test_creation_et_modification_lead(session: SessionSql, client: TestClient) -> None:
    reponse = client.post("/api/v1/leads", json={"nom": "clement", "prenom": "SERGE", "telephone": "06 10 20 30 43"})
    assert reponse.status_code == 201, reponse.text
    assert (reponse.json()["prenom"], reponse.json()["nom"]) == ("Serge", "CLEMENT")

    lead = make_lead(session, nom="Dumas", prenom="Roger")
    reponse = client.patch(f"/api/v1/leads/{lead.id}", json={"prenom": "roger", "nom": "dumas"})
    assert reponse.status_code == 200, reponse.text
    assert (reponse.json()["prenom"], reponse.json()["nom"]) == ("Roger", "DUMAS")


def test_import_de_leads(session: SessionSql, client: TestClient) -> None:
    reponse = client.post(
        "/api/v1/leads/import",
        json={
            "origine": "linkedin",
            "conseiller_id": str(ID_UTILISATEUR_DEV),
            "lignes": [{"nom": "tessier", "prenom": "JACQUES", "telephone": "06 10 20 30 41"}],
        },
    )
    assert reponse.status_code == 201, reponse.text
    importee = session.query(Personne).filter(Personne.telephone.like("%41")).one()
    assert (importee.prenom, importee.nom) == ("Jacques", "TESSIER")


def test_creation_conjoint(session: SessionSql, client: TestClient) -> None:
    personne = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/foyer/conjoint",
        json={"civilite": "M.", "nom": "vasseur", "prenom": "PIERRE"},
    )
    assert reponse.status_code == 201, reponse.text
    conjoint = session.get(Personne, uuid.UUID(reponse.json()["personne_id"]))
    assert (conjoint.prenom, conjoint.nom) == ("Pierre", "VASSEUR")


def test_nom_deja_en_base_inchange_si_on_ne_l_ecrit_pas(session: SessionSql) -> None:
    """Les noms déjà en base ne sont pas modifiés. Une
    autre colonne écrite ne reforme pas le nom ; l'affichage s'en charge."""
    personne = make_personne(session, nom="Clement", prenom="Serge")
    session.execute(
        sa.update(Personne)
        .where(Personne.id == personne.id)
        .values(nom="clement", prenom="SERGE")
    )
    session.refresh(personne)
    personne.telephone = "06 10 20 30 42"
    session.flush()
    session.refresh(personne)
    assert (personne.prenom, personne.nom) == ("SERGE", "clement")

