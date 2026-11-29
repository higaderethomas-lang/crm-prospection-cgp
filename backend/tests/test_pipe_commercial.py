"""Pipe commercial : cinq étapes (R-1, R0, R1, R2, Rsign), business potentiel
saisi à la main, kanban et sortie du pipe par la signature (dossier marqué
signé, sans client ni affaire)."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.activite import EstimationBusiness, Potentiel, RendezVous
from app.models.crm import Personne
from app.services.horloge import aujourdhui_paris
from tests.factories import make_prospect_avec_opportunite

def _demain() -> date:
    """Calculé à l'appel : une constante du module glisse si la suite passe minuit."""
    return aujourdhui_paris() + timedelta(days=1)


def _potentiel(client: TestClient, personne_id, **montants) -> dict:
    ligne = {"domaine": "epargne", **montants}
    reponse = client.post(
        f"/api/v1/personnes/{personne_id}/potentiels", json={"lignes": [ligne]}
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def _changer(client: TestClient, personne_id, cible: str):
    return client.patch(
        f"/api/v1/prospects/{personne_id}/etape",
        json={"etape_cible": cible, "date_rdv": _demain().isoformat()},
    )


# --- Potentiels ---------------------------------------------------------------


def test_potentiel_cree_lu_modifie_supprime(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    cree = _potentiel(client, personne.id, montant_pu=50000, montant_ps=10000)
    lignes = cree if isinstance(cree, list) else cree.get("lignes", cree.get("elements"))
    ligne = lignes[0]
    assert ligne["affaire_id"] is None

    lus = client.get(f"/api/v1/personnes/{personne.id}/potentiels").json()
    assert lus["totaux"]["montant_pu"] == 50000

    r = client.patch(f"/api/v1/potentiels/{ligne['id']}", json={"montant_pu": 70000})
    assert r.status_code == 200, r.text
    assert client.get(
        f"/api/v1/personnes/{personne.id}/potentiels"
    ).json()["totaux"]["montant_pu"] == 70000

    assert client.delete(f"/api/v1/potentiels/{ligne['id']}").status_code == 204
    assert session.query(Potentiel).filter_by(personne_id=personne.id).count() == 0


def test_potentiel_sans_montant_refuse(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    r = client.post(
        f"/api/v1/personnes/{personne.id}/potentiels",
        json={"lignes": [{"domaine": "epargne"}]},
    )
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "montant_requis"


def test_element_prospect_porte_le_potentiel(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    _potentiel(client, personne.id, montant_pu=12000, montant_pp_annualise=2400)
    elements = client.get("/api/v1/prospects", params={"recherche": personne.nom}).json()
    element = next(e for e in elements["elements"] if e["id"] == str(personne.id))
    assert element["potentiel"]["montant_pu"] == 12000
    assert element["potentiel"]["montant_pp_annualise"] == 2400


# --- Étapes R2 et Rsign -------------------------------------------------------


def test_r2_exige_le_business(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    r = _changer(client, personne.id, "r2")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "business_requis"

    _potentiel(client, personne.id, montant_pu=30000)
    r = _changer(client, personne.id, "r2")
    assert r.status_code == 200, r.text
    assert r.json()["etape"] == "r2"


def test_r2_vers_rsign_puis_recul(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r2")
    r = _changer(client, personne.id, "r_sign")
    assert r.status_code == 200, r.text
    rdv = session.query(RendezVous).filter_by(opportunite_id=opportunite.id).all()
    assert {x.type for x in rdv} == {"allocation", "signature"}

    assert _changer(client, personne.id, "r2").json()["etape"] == "r2"


def test_etapes_non_adjacentes_refusees(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r1")
    _potentiel(client, personne.id, montant_pu=1000)
    r = _changer(client, personne.id, "r_sign")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "etape_invalide"


def test_chaque_transition_ecrit_une_estimation(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r1")
    _potentiel(client, personne.id, montant_pu=40000)
    _changer(client, personne.id, "r2")
    estimation = session.query(EstimationBusiness).filter_by(opportunite_id=opportunite.id, etape="r2").one()
    assert (estimation.etape_precedente, estimation.etape) == ("r1", "r2")
    assert float(estimation.montant_pu) == 40000

    historique = client.get(f"/api/v1/personnes/{personne.id}/potentiels/historique")
    assert historique.status_code == 200, historique.text


# --- Kanban -------------------------------------------------------------------


def test_kanban_cinq_colonnes_et_totaux(session: SessionSql, client: TestClient) -> None:
    for etape in ("r_moins_1", "r0", "r1", "r2", "r_sign"):
        personne, _ = make_prospect_avec_opportunite(session, etape=etape, nom=f"Pipe {etape}")
        _potentiel(client, personne.id, montant_pu=1000)
    perdu, _ = make_prospect_avec_opportunite(
        session, etape="r1", statut_opportunite="perdue", nom="Pipe perdu"
    )

    kanban = client.get("/api/v1/crm/kanban", params={"recherche": "Pipe"}).json()
    assert [c["etape"] for c in kanban["etapes"]] == ["r_moins_1", "r0", "r1", "r2", "r_sign"]
    for colonne in kanban["etapes"]:
        noms = {c["nom"].lower() for c in colonne["cartes"]}
        assert f"pipe {colonne['etape']}" in noms
        assert "pipe perdu" not in noms
    # Le bandeau vaut la somme des colonnes.
    assert kanban["totaux"]["montant_pu"] == sum(
        c["totaux"]["montant_pu"] for c in kanban["etapes"]
    )


# --- Signature ----------------------------------------------------------------


def test_signature_sort_du_pipe(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r_sign", nom="Signataire")
    _potentiel(client, personne.id, montant_pu=80000)
    r = client.post(
        f"/api/v1/prospects/{personne.id}/signature",
        json={"date_signature": aujourdhui_paris().isoformat(), "commentaire": "Signé au cabinet"},
    )
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["etape"] is None and corps["date_prochain_rdv"] is None

    session.refresh(opportunite)
    assert opportunite.statut == "signee"
    # Ni client ni affaire : la personne reste un prospect.
    assert session.get(Personne, personne.id).statut == "prospect"
    rdv = session.query(RendezVous).filter_by(opportunite_id=opportunite.id, type="signature").one()
    assert rdv.statut == "honore"

    # Hors du pipe et des actifs, retrouvable par le filtre `signes`.
    kanban = client.get("/api/v1/crm/kanban", params={"recherche": "Signataire"}).json()
    assert all(not c["cartes"] for c in kanban["etapes"])
    signes = client.get("/api/v1/prospects", params={"signes": "true"}).json()["elements"]
    assert str(personne.id) in {e["id"] for e in signes}

    # Un dossier signé ne se réactive pas.
    r = client.post(
        f"/api/v1/prospects/{personne.id}/reactivation",
        json={"etape": "r1", "date_rdv": _demain().isoformat()},
    )
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "dossier_signe"


def test_signature_hors_rsign_refusee(session: SessionSql, client: TestClient) -> None:
    personne, _ = make_prospect_avec_opportunite(session, etape="r2")
    r = client.post(
        f"/api/v1/prospects/{personne.id}/signature",
        json={"date_signature": aujourdhui_paris().isoformat()},
    )
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "etape_invalide"


def test_signature_date_future_refusee(session: SessionSql, client: TestClient) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session, etape="r_sign")
    r = client.post(
        f"/api/v1/prospects/{personne.id}/signature",
        json={"date_signature": _demain().isoformat()},
    )
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "champs_invalides"
    session.refresh(opportunite)
    assert opportunite.statut == "en_cours"


def test_entree_directe_en_rsign_refusee(session: SessionSql, client: TestClient) -> None:
    """Une personne hors pipe entre à R-1, R0, R1 ou R2, jamais à Rsign."""
    personne, _ = make_prospect_avec_opportunite(session)
    session.query(RendezVous).delete()
    from app.models.crm import Opportunite

    session.query(Opportunite).filter_by(personne_id=personne.id).delete()
    session.flush()
    r = client.post(f"/api/v1/prospects/{personne.id}/entree-pipe", json={"etape": "r_sign"})
    assert r.status_code == 422
    assert r.json()["erreur"]["code"] == "etape_invalide"
