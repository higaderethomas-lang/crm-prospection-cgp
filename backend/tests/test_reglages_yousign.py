"""Les routes du compte Yousign du cabinet."""

import pytest

from app.services import mentions_legales
from app.models.organisation import UtilisateurCabinet
from tests.factories import make_utilisateur
from tests.faux_yousign import FauxYousign, brancher, reponses_onboarding

CORPS = {"email": "titulaire@cabinet.test", "mot_de_passe": "secret", "consentement": True}


@pytest.fixture
def cabinet(session, utilisateur_dev):
    cabinet = mentions_legales.cabinet_de(session, utilisateur_dev)
    cabinet.titulaire_id = utilisateur_dev.id
    session.flush()
    return cabinet


def test_les_routes_exigent_une_session(client_anonyme):
    assert client_anonyme.get("/api/v1/reglages/yousign").status_code == 401


def test_un_membre_lit_mais_ne_modifie_pas(client, session, cabinet, utilisateur_dev):
    # Le titulaire se lit sur le rattachement : le compte
    # de dev, titulaire par le seed, est rétrogradé, Bertin prend sa place.
    session.get(UtilisateurCabinet, (utilisateur_dev.id, cabinet.id)).role = "conseiller"
    cabinet.titulaire_id = make_utilisateur(
        session, cabinet=cabinet, role="titulaire", nom="Bertin", prenom="Henri"
    ).id
    session.flush()
    lu = client.get("/api/v1/reglages/yousign")
    assert lu.status_code == 200 and lu.json()["modifiable"] is False
    for methode, chemin in (("put", "/api/v1/reglages/yousign"), ("post", "/api/v1/reglages/yousign/test"), ("delete", "/api/v1/reglages/yousign")):
        kwargs = {"json": CORPS} if methode == "put" else {}
        reponse = getattr(client, methode)(chemin, **kwargs)
        assert reponse.status_code == 403, (methode, reponse.text)
        assert reponse.json()["erreur"]["code"] == "acces_interdit"


def test_le_titulaire_enregistre_et_ne_relit_aucun_secret(client, cabinet, monkeypatch):
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    reponse = client.put("/api/v1/reglages/yousign", json=CORPS)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["configure"] is True and corps["etat"] == "connecte"
    assert corps["email_masque"] == "t***@cabinet.test"
    assert "secret" not in reponse.text and "titulaire@cabinet.test" not in reponse.text
    assert set(corps) == {"configure", "modifiable", "email_masque", "espace", "etat", "message",
                          "dernier_controle_le", "consentement_le", "consentement_par",
                          "cabinet_nom"}


def test_plusieurs_espaces_rendent_409_avec_la_liste(client, cabinet, monkeypatch):
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding(espaces=(("ws_1", "Siège"), ("ws_2", "Agence")))))
    reponse = client.put("/api/v1/reglages/yousign", json=CORPS)
    assert reponse.status_code == 409
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "espace_a_choisir"
    assert erreur["details"]["espaces"] == [{"id": "ws_1", "nom": "Siège"}, {"id": "ws_2", "nom": "Agence"}]
    assert client.put("/api/v1/reglages/yousign", json={**CORPS, "workspace_id": "ws_2"}).status_code == 200


def test_un_corps_incomplet_est_refuse(client, cabinet):
    assert client.put("/api/v1/reglages/yousign", json={**CORPS, "email": ""}).json()["erreur"]["code"] == "champs_invalides"
    sans = client.put("/api/v1/reglages/yousign", json={**CORPS, "consentement": False})
    assert sans.status_code == 422 and sans.json()["erreur"]["code"] == "consentement_requis"


def test_tester_sans_compte_puis_supprimer(client, cabinet, monkeypatch):
    assert client.post("/api/v1/reglages/yousign/test").json()["erreur"]["code"] == "compte_signature_absent"
    brancher(monkeypatch, FauxYousign(reponses=reponses_onboarding()))
    client.put("/api/v1/reglages/yousign", json=CORPS)
    assert client.post("/api/v1/reglages/yousign/test").json()["etat"] == "connecte"
    assert client.delete("/api/v1/reglages/yousign").status_code == 204
    assert client.get("/api/v1/reglages/yousign").json()["configure"] is False
