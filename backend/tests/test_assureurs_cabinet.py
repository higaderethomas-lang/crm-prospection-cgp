"""La liste des assureurs d'un cabinet : routes, droits et impression au DER
(catégories a et b). Données fictives."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.conformite_cabinet import Assureur
from app.models.organisation import Utilisateur
from tests.conftest import signer_jeton
from tests.factories import make_assureur, make_cabinet, make_utilisateur
from tests.lisible import lisible
from tests.socle import ID_CABINET_DEV
from tests.test_rapport_der import _rendre

URL = f"/api/v1/cabinets/{ID_CABINET_DEV}/assureurs"


def _entetes(utilisateur: Utilisateur) -> dict[str, str]:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


def test_ajouter_lister_retirer(session: SessionSql, client: TestClient) -> None:
    r = client.post(URL, json={"nom": "Assurances du Littoral"})
    assert r.status_code == 201, r.text
    assureur_id = r.json()["id"]
    assert [a["nom"] for a in client.get(URL).json()["elements"]] == ["Assurances du Littoral"]

    assert client.delete(f"{URL}/{assureur_id}").status_code == 204
    assert client.get(URL).json()["elements"] == []
    # Retirer désactive : la ligne reste, pour les conventions déjà déposées.
    assert session.get(Assureur, assureur_id).actif is False

    # Le rajouter le réactive, sans doublon.
    r = client.post(URL, json={"nom": "assurances du littoral"})
    assert r.status_code == 201 and r.json()["id"] == assureur_id


def test_doublon_refuse(session: SessionSql, client: TestClient) -> None:
    make_assureur(session, nom="Prévoyance des Coteaux")
    r = client.post(URL, json={"nom": "PRÉVOYANCE DES COTEAUX"})
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "assureur_existant"


def test_conseiller_lit_mais_n_ecrit_pas(session: SessionSql, client: TestClient) -> None:
    from app.models.organisation import Cabinet

    conseiller = make_utilisateur(session, session.get(Cabinet, ID_CABINET_DEV), role="conseiller")
    assert client.get(URL, headers=_entetes(conseiller)).status_code == 200
    r = client.post(URL, json={"nom": "Mutuelle Exemple"}, headers=_entetes(conseiller))
    assert r.status_code == 403


def test_cabinet_hors_perimetre_introuvable(session: SessionSql, client: TestClient) -> None:
    autre = make_cabinet(session)
    assert client.get(f"/api/v1/cabinets/{autre.id}/assureurs").status_code == 404


def test_der_imprime_la_liste_en_categorie_b(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    make_assureur(session, nom="Assurances du Littoral")
    make_assureur(session, nom="Vie Exemple Mutuelle")
    make_assureur(session, nom="Retirée Exemple", actif=False)
    html = lisible(_rendre(session, utilisateur_dev, categorie_courtier="b"))
    assert "les entreprises d'assurance avec lesquelles il travaille sont les suivantes" in html
    assert "Assurances du Littoral" in html and "Vie Exemple Mutuelle" in html
    assert "Retirée Exemple" not in html


def test_der_sans_liste_reste_sur_simple_demande(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = lisible(_rendre(session, utilisateur_dev, categorie_courtier="a"))
    assert "disponible sur simple demande" in html
