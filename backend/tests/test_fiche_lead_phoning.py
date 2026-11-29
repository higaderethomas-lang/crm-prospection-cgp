"""Fiche et tableau des leads alignés sur le fichier de phoning (migration
0217) : l'import garde la holding, la société commerciale, le
commentaire et le RGPD du fichier ; la liste les rend, trie sur CA et
résultat, et dit « Pris le »."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from tests.socle import ID_UTILISATEUR_DEV
from app.services import pot_commun
from app.services.horloge import aujourdhui_paris
from tests.factories import make_lead

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")

LIGNE_PHONING = {
    "nom": "TESSIER", "prenom": "Jacques", "telephone": "06 12 34 56 78",
    "titre_poste": "Président", "annee_naissance": 1962,
    "entreprise": "Tessier Holding", "entreprise_siren": "123456789",
    "entreprise_forme": "SAS", "entreprise_ca": 2500000, "entreprise_resultat": 310000,
    "entreprise_exercice": "2024", "entreprise_naf": "6420Z",
    "entreprise_ville": "Lyon", "entreprise_region": "Auvergne-Rhône-Alpes",
    "societe_op_nom": "Tessier Industrie", "societe_op_siren": "987654321",
    "societe_op_ca": 8000000, "entreprise_effectif": "50-99",
    "entreprise_activite": "Mécanique", "entreprise_autres": "Tessier Immo",
    "commentaire_import": "Rappeler après 18 h", "source_donnees": "Annuaire",
    "base_legale": "Intérêt légitime", "date_collecte": "2026-10-01",
    "date_purge": "2029-10-01",
}


def _importer(client: TestClient, *lignes: dict) -> list[str]:
    r = client.post(
        "/api/v1/leads/import",
        json={"origine": "linkedin", "conseiller_id": str(ID_UTILISATEUR_DEV), "lignes": list(lignes)},
    )
    assert r.status_code == 201, r.text
    return r.json()["lead_ids"]


def _lister(client: TestClient, **params) -> list[dict]:
    r = client.get("/api/v1/leads", params=params)
    assert r.status_code == 200, r.text
    return r.json()["elements"]


def test_import_garde_toute_la_fiche_phoning(client: TestClient) -> None:
    [lead_id] = _importer(client, LIGNE_PHONING)
    [lead] = [l for l in _lister(client) if l["id"] == lead_id]
    attendu = {k: v for k, v in LIGNE_PHONING.items() if k not in ("telephone",)}
    for cle, valeur in attendu.items():
        assert lead[cle] == valeur, cle
    # Le RGPD du fichier n'est pas remplacé par le défaut.
    assert lead["date_purge"] == "2029-10-01"


def test_import_sans_rgpd_garde_le_defaut(client: TestClient) -> None:
    [lead_id] = _importer(client, {"nom": "GUILLOT", "telephone": "06 55 44 33 22"})
    [lead] = [l for l in _lister(client) if l["id"] == lead_id]
    assert lead["base_legale"] == pot_commun.BASE_LEGALE_PAR_DEFAUT
    assert lead["date_collecte"] == aujourdhui_paris().isoformat()
    assert lead["societe_op_nom"] is None and lead["annee_naissance"] is None


def test_annee_hors_bornes_refusee(client: TestClient) -> None:
    r = client.post(
        "/api/v1/leads/import",
        json={"origine": "linkedin", "lignes": [{"nom": "BOYER", "telephone": "0611223344", "annee_naissance": 1850}]},
    )
    assert r.status_code == 422


def test_tri_par_ca_et_resultat(client: TestClient, session: SessionSql) -> None:
    petit = make_lead(session, nom="DOUCET", telephone="06 11 11 11 11")
    grand = make_lead(session, nom="GUILLOT", telephone="06 22 22 22 22")
    petit.entreprise_ca, petit.entreprise_resultat = 100_000, 90_000
    grand.entreprise_ca, grand.entreprise_resultat = 900_000, 10_000
    session.flush()
    def ids(**p: str) -> list[str]:
        les_deux = {str(petit.id), str(grand.id)}
        return [lead["id"] for lead in _lister(client, **p) if lead["id"] in les_deux]

    assert ids(tri="entreprise_ca", ordre="desc") == [str(grand.id), str(petit.id)]
    assert ids(tri="entreprise_resultat", ordre="desc") == [str(petit.id), str(grand.id)]


def test_pris_le_est_le_dernier_appel_conclu_en_rdv(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, nom="LAMBERT", conseiller_id=ID_UTILISATEUR_DEV)
    session.flush()
    [avant] = [l for l in _lister(client) if l["id"] == str(lead.id)]
    assert avant["rdv_pris_le"] is None
    r = client.post(
        f"/api/v1/leads/{lead.id}/appels",
        json={"resultat": "rdv", "date_prevue": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()},
    )
    assert r.status_code == 201, r.text
    assert r.json()["rdv_pris_le"] is not None


def test_patch_exercice_region_autres(client: TestClient, session: SessionSql) -> None:
    lead = make_lead(session, nom="FABRE", conseiller_id=ID_UTILISATEUR_DEV)
    session.flush()
    r = client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"entreprise_exercice": "2025", "entreprise_region": "Bretagne", "entreprise_autres": "Fabre SCI"},
    )
    assert r.status_code == 200, r.text
    assert (r.json()["entreprise_exercice"], r.json()["entreprise_region"], r.json()["entreprise_autres"]) == (
        "2025", "Bretagne", "Fabre SCI",
    )


def test_purge_efface_les_nouveaux_champs(client: TestClient, session: SessionSql) -> None:
    [lead_id] = _importer(client, {**LIGNE_PHONING, "date_purge": "2026-01-01"})
    pot_commun.purger_leads_echus(session, aujourdhui_paris())
    session.expire_all()
    personne = session.get(Personne, uuid.UUID(lead_id))
    assert personne.societe_op_nom is None and personne.commentaire_import is None
    assert personne.annee_naissance is None and personne.entreprise_autres is None


def test_informations_supplementaires_deviennent_un_commentaire(client: TestClient) -> None:
    """Les colonnes du fichier sans champ : un
    commentaire de la fiche, au nom de qui importe ; rien sans elles."""
    avec, sans = _importer(
        client,
        {"nom": "DOUCET", "telephone": "06 11 11 11 11",
         "informations_supplementaires": "adresse : 1 rue de la Paix\ncode_postal : 69001"},
        {"nom": "BOYER", "telephone": "06 22 22 22 22", "informations_supplementaires": "  "},
    )
    commentaires = client.get(f"/api/v1/personnes/{avec}/interactions").json()["elements"]
    assert [c["texte"] for c in commentaires] == [
        "Informations du fichier d'import :\nadresse : 1 rue de la Paix\ncode_postal : 69001"
    ]
    assert commentaires[0]["auteur_nom"]
    assert client.get(f"/api/v1/personnes/{sans}/interactions").json()["elements"] == []
