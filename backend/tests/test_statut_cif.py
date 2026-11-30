"""Statut CIF du cabinet : déclaration, règles, porte réservée au titulaire."""

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet
from tests.conftest import signer_jeton
from tests.factories import make_cabinet, make_utilisateur

CIF_SEUL = {
    "agrement_cif": True,
    "agrement_coa": False,
    "agrement_carte_t": False,
    "categorie_orias_assurance": None,
    "association": None,
    "association_cif": "cncef",
    "conseil_cif_independant": False,
    "encaisse_des_fonds": False,
    "categorie_courtier": None,
    "niveau_conseil": None,
    "evaluation_periodique_souscrite": False,
    "assureurs_plus_33_pct": [],
}


def _url(cabinet) -> str:
    return f"/api/v1/cabinets/{cabinet.id}/agrements"


def _entetes(utilisateur) -> dict[str, str]:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


def _titulaire(session: SessionSql, cabinet: Cabinet):
    return make_utilisateur(session, cabinet=cabinet, role="titulaire")


def test_declarer_cif_seul(session, client):
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    r = client.put(_url(cabinet), json=CIF_SEUL, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["cabinet"]["agrement_cif"] is True
    assert r.json()["cabinet"]["association_cif"] == "cncef"
    session.refresh(cabinet)
    assert cabinet.agrement_cif is True
    assert cabinet.association_cif == "cncef"
    assert cabinet.conseil_cif_independant is False


def test_cif_exige_association_et_independance(session, client):
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    corps = {**CIF_SEUL, "association_cif": None, "conseil_cif_independant": None}
    r = client.put(_url(cabinet), json=corps, headers=h)
    assert r.status_code == 422
    details = r.json()["erreur"]["details"]
    assert "association_cif" in details
    assert "conseil_cif_independant" in details


def test_cif_refuse_encaissement(session, client):
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    r = client.put(_url(cabinet), json={**CIF_SEUL, "encaisse_des_fonds": True}, headers=h)
    assert r.status_code == 422
    details = r.json()["erreur"]["details"]
    assert "encaisse_des_fonds" in details


def test_aucun_statut_principal_refuse(session, client):
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    corps = {**CIF_SEUL, "agrement_cif": False, "agrement_carte_t": True}
    r = client.put(_url(cabinet), json=corps, headers=h)
    assert r.status_code == 422
    details = r.json()["erreur"]["details"]
    assert "agrement_cif" in details


def test_assistante_ne_modifie_pas_les_statuts(session, client):
    cabinet = make_cabinet(session)
    assistante = make_utilisateur(session, cabinet=cabinet, role="assistante")
    titulaire = _titulaire(session, cabinet)
    assert client.put(_url(cabinet), json=CIF_SEUL, headers=_entetes(assistante)).status_code == 403
    assert client.put(_url(cabinet), json=CIF_SEUL, headers=_entetes(titulaire)).status_code == 200


def test_statuts_modifies_le(session, client):
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    assert cabinet.statuts_modifies_le is None
    assert client.put(_url(cabinet), json=CIF_SEUL, headers=h).status_code == 200
    session.refresh(cabinet)
    pose = cabinet.statuts_modifies_le
    assert pose is not None
    assert client.put(_url(cabinet), json=CIF_SEUL, headers=h).status_code == 200
    session.refresh(cabinet)
    assert cabinet.statuts_modifies_le == pose
