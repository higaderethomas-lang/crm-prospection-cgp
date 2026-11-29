"""La fiche du cabinet (`app/routers/cabinet.py`) : lecture, écriture par
l'admin groupe, le titulaire et l'assistante, refus aux autres."""


from app.models.organisation import Cabinet
from tests.conftest import signer_jeton
from tests.factories import make_admin_groupe, make_cabinet, make_utilisateur
from tests.socle import ID_CABINET_DEV


def _entete(utilisateur) -> dict:
    return {"Authorization": f"Bearer {signer_jeton(sub=utilisateur.id)}"}


def test_mes_cabinets_rend_le_cabinet_du_titulaire_et_son_role(client) -> None:
    reponse = client.get("/api/v1/administration/mes-cabinets")
    assert reponse.status_code == 200
    elements = reponse.json()["elements"]
    assert [e["id"] for e in elements] == [str(ID_CABINET_DEV)]
    assert elements[0]["mon_role"] == "titulaire"
    assert elements[0]["modifiable"] is True
    assert elements[0]["fiche_der"]["complete"] is True


def test_le_titulaire_modifie_l_identite_de_son_cabinet(client) -> None:
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{ID_CABINET_DEV}",
        json={"siren": "123 456 789", "code_orias": "12345678", "rgpd_dpo": "  "},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["siren"] == "123456789"
    assert corps["rgpd_dpo"] is None


def test_le_titulaire_ne_touche_pas_aux_champs_du_groupe(client) -> None:
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{ID_CABINET_DEV}", json={"nom": "Autre nom"}
    )
    assert reponse.status_code == 403
    assert reponse.json()["erreur"]["code"] == "acces_interdit"


def test_l_assistante_ecrit_la_fiche(session, client) -> None:
    assistante = make_utilisateur(session, session.get(Cabinet, ID_CABINET_DEV), role="assistante")
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{ID_CABINET_DEV}",
        json={"mediateur_nom": "Médiateur exemple"},
        headers=_entete(assistante),
    )
    assert reponse.status_code == 200
    assert reponse.json()["mediateur_nom"] == "Médiateur exemple"


def test_l_admin_groupe_renomme_un_cabinet(session, client) -> None:
    admin = make_admin_groupe(session)
    autre = make_cabinet(session)
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{autre.id}",
        json={"nom": "Cabinet Renommé", "statut": "inactif"},
        headers=_entete(admin),
    )
    assert reponse.status_code == 200
    assert reponse.json()["nom"] == "Cabinet Renommé"
    assert reponse.json()["mon_role"] is None


def test_niveau_trois_hors_categorie_c_refuse(client) -> None:
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{ID_CABINET_DEV}",
        json={"categorie_courtier": "b", "niveau_conseil": 3},
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_periode_rcp_inversee_refusee(client) -> None:
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{ID_CABINET_DEV}",
        json={"rcp_date_debut": "2026-06-01", "rcp_date_expiration": "2026-01-01"},
    )
    assert reponse.status_code == 422


def test_un_champ_non_effacable_a_null_refuse(client) -> None:
    reponse = client.patch(
        f"/api/v1/administration/cabinets/{ID_CABINET_DEV}",
        json={"encaisse_des_fonds": None},
    )
    assert reponse.status_code == 422
