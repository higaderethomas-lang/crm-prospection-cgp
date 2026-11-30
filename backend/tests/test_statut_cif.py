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
    r = client.put(_url(cabinet), json=CIF_SEUL, headers=_entetes(assistante))
    assert r.status_code == 403
    assert r.json()["erreur"]["message"] == "Statuts réservés au titulaire du cabinet."
    session.refresh(cabinet)
    assert cabinet.agrement_cif is False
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
    # Un champ suivi qui change date à nouveau.
    r = client.put(_url(cabinet), json={**CIF_SEUL, "association_cif": "cncgp"}, headers=h)
    assert r.status_code == 200
    session.refresh(cabinet)
    assert cabinet.statuts_modifies_le > pose


def _patch(client, cabinet, utilisateur, **corps):
    return client.patch(
        f"/api/v1/administration/cabinets/{cabinet.id}", json=corps, headers=_entetes(utilisateur)
    )


def test_patch_conditions_mission_et_rto(session, client):
    cabinet = make_cabinet(session)
    corps = {
        "conditions_mission_cif": {
            "mode_remuneration": "mixte", "honoraires_montant": "1500",
            "duree_mois": 12, "suivi_periodique": True,
        },
        "rto_remuneration": "honoraires",
        "rto_bareme": [{"libelle": "Ordre", "montant": "50"}],
    }
    for role in ("titulaire", "assistante"):
        u = make_utilisateur(session, cabinet=cabinet, role=role)
        r = _patch(client, cabinet, u, **corps)
        assert r.status_code == 200, r.text
        session.refresh(cabinet)
        assert cabinet.conditions_mission_cif["duree_mois"] == 12
        assert cabinet.rto_remuneration == corps["rto_remuneration"]
        assert cabinet.rto_bareme == [{"libelle": "Ordre", "montant": "50"}]
        assert r.json()["rto_bareme"] == [{"libelle": "Ordre", "montant": "50"}]
        corps = {**corps, "rto_remuneration": "aucune"}


def test_patch_rto_refus(session, client):
    cabinet = make_cabinet(session)
    u = make_utilisateur(session, cabinet=cabinet, role="titulaire")
    assert _patch(client, cabinet, u, rto_bareme=None).status_code == 422
    assert _patch(client, cabinet, u, rto_remuneration="gratuit").status_code == 422
    session.refresh(cabinet)
    assert cabinet.rto_bareme == [] and cabinet.rto_remuneration is None


def test_patch_conditions_mission_refus(session, client):
    cabinet = make_cabinet(session)
    u = make_utilisateur(session, cabinet=cabinet, role="titulaire")
    base = {"mode_remuneration": "honoraires", "honoraires_montant": "900",
            "duree_mois": 12, "suivi_periodique": True}
    for mauvais in (
        {**base, "honoraires_montant": " "},
        {**base, "mode_remuneration": "mixte", "honoraires_montant": ""},
        {**base, "duree_mois": 0},
    ):
        r = _patch(client, cabinet, u, conditions_mission_cif=mauvais)
        assert r.status_code == 422, r.text
    session.refresh(cabinet)
    assert cabinet.conditions_mission_cif is None
    r = _patch(client, cabinet, u, conditions_mission_cif={
        **base, "mode_remuneration": "commissions", "honoraires_montant": "",
    })
    assert r.status_code == 200, r.text
