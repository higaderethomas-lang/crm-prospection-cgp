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


# --- Revue finale : l'encaissement de fonds, le PATCH des statuts ---------

CIF_COA = {
    **CIF_SEUL,
    "agrement_coa": True,
    "categorie_orias_assurance": "coa",
    "categorie_courtier": "b",
    "niveau_conseil": 1,
}


def _admin(session: SessionSql):
    return make_utilisateur(session, role_global="admin_groupe")


def test_cif_et_coa_peut_encaisser_des_fonds(session, client):
    """Seul un CIF SANS COA est privé d'encaissement : avec le COA, les
    primes s'encaissent au titre de l'assurance."""
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    r = client.put(_url(cabinet), json={**CIF_COA, "encaisse_des_fonds": True}, headers=h)
    assert r.status_code == 200, r.text
    session.refresh(cabinet)
    assert cabinet.encaisse_des_fonds is True


def test_patch_juge_le_statut_sur_le_resultat(session, client):
    cabinet = make_cabinet(session)
    h = _entetes(_titulaire(session, cabinet))
    assert client.put(_url(cabinet), json=CIF_COA, headers=h).status_code == 200
    admin = _admin(session)
    # CIF et COA : l'encaissement passe par le PATCH aussi.
    r = _patch(client, cabinet, admin, encaisse_des_fonds=True)
    assert r.status_code == 200, r.text
    # Retirer le COA d'un CIF qui encaisse : le résultat serait incohérent.
    r = _patch(client, cabinet, admin, agrement_coa=False)
    assert r.status_code == 422, r.text
    assert "encaisse_des_fonds" in r.json()["erreur"]["details"]
    session.refresh(cabinet)
    assert cabinet.agrement_coa is True
    # Les deux ensemble : cohérent.
    r = _patch(client, cabinet, admin, agrement_coa=False, encaisse_des_fonds=False)
    assert r.status_code == 200, r.text
    # CIF seul : l'encaissement est refusé.
    r = _patch(client, cabinet, admin, encaisse_des_fonds=True)
    assert r.status_code == 422, r.text
    assert "encaisse_des_fonds" in r.json()["erreur"]["details"]
    session.refresh(cabinet)
    assert cabinet.encaisse_des_fonds is False


def _cabinet_coa(session: SessionSql) -> Cabinet:
    cabinet = make_cabinet(session)
    cabinet.agrement_coa = True
    session.flush()
    return cabinet


def test_patch_refuse_un_cabinet_sans_statut_principal(session, client):
    cabinet = _cabinet_coa(session)
    r = _patch(client, cabinet, _admin(session), agrement_coa=False)
    assert r.status_code == 422, r.text
    assert "agrement_coa" in r.json()["erreur"]["details"]
    session.refresh(cabinet)
    assert cabinet.agrement_coa is True


def test_patch_d_un_statut_date_statuts_modifies_le(session, client):
    cabinet = _cabinet_coa(session)
    admin = _admin(session)
    assert cabinet.statuts_modifies_le is None
    # Un champ hors statut ne date rien.
    assert _patch(client, cabinet, admin, nom_commercial="Autre nom").status_code == 200
    session.refresh(cabinet)
    assert cabinet.statuts_modifies_le is None
    # Un statut reçu mais inchangé non plus.
    assert _patch(client, cabinet, admin, agrement_coa=True).status_code == 200
    session.refresh(cabinet)
    assert cabinet.statuts_modifies_le is None
    r = _patch(client, cabinet, admin, agrement_carte_t=True)
    assert r.status_code == 200, r.text
    session.refresh(cabinet)
    pose = cabinet.statuts_modifies_le
    assert pose is not None
    # Servi au format de l'API (`DatetimeZ`).
    assert r.json()["statuts_modifies_le"].endswith("Z")
    assert _patch(client, cabinet, admin, association="cncgp").status_code == 200
    session.refresh(cabinet)
    assert cabinet.statuts_modifies_le > pose


def test_octet_nul_et_longueurs_refuses(session, client):
    cabinet = make_cabinet(session)
    u = make_utilisateur(session, cabinet=cabinet, role="titulaire")
    h = _entetes(u)
    r = client.put(_url(cabinet), json={**CIF_SEUL, "numero_adherent_cif": "A\x00B"}, headers=h)
    assert r.status_code == 422, r.text
    r = client.put(_url(cabinet), json={**CIF_SEUL, "numero_adherent_cif": "A" * 51}, headers=h)
    assert r.status_code == 422, r.text
    mission = {"mode_remuneration": "honoraires", "duree_mois": 12, "suivi_periodique": True}
    for corps in (
        {"conditions_mission_cif": {**mission, "honoraires_montant": "9\x0000"}},
        {"conditions_mission_cif": {**mission, "honoraires_montant": "9" * 201}},
        {"rto_bareme": [{"libelle": "Ordre\x00", "montant": "50"}]},
        {"rto_bareme": [{"libelle": "Ordre", "montant": "5\x000"}]},
        {"rto_bareme": [{"libelle": "x" * 201, "montant": "50"}]},
        {"rto_bareme": [{"libelle": "Ordre", "montant": "5" * 101}]},
    ):
        r = _patch(client, cabinet, u, **corps)
        assert r.status_code == 422, (corps, r.text)
    session.refresh(cabinet)
    assert cabinet.rto_bareme == [] and cabinet.conditions_mission_cif is None
