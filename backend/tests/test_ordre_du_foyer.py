"""L'ordre du foyer : qui vient en premier, rendu par l'API.

Un foyer de deux personnes s'affichera sur un écran unique ; l'ordre de ses
membres doit donc être stable, identique des deux côtés, et indépendant du
porteur du bilan. `foyer.premier_membre_id` le stocke : la personne DEPUIS
LAQUELLE on crée le conjoint ou rattache un contact est la première.

Personnages du roster fictif fermé : Géraldine et Pierre Vasseur, Patrick Fabre.
"""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Foyer, Personne
from tests.factories import (
    make_cabinet,
    make_fiche_patrimoniale,
    make_foyer,
    make_personne,
    version_lue,
)


def _ordre(client: TestClient, personne_id: uuid.UUID) -> list[str]:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/foyer")
    assert reponse.status_code == 200
    return [membre["id"] for membre in reponse.json()["ordre"]]


def _anciennete(session: SessionSql, personne: Personne, jours: int) -> None:
    """Fixe `created_at` : dans une transaction de test, `now()` est le même
    pour tous, l'ancienneté ne départagerait rien."""
    personne.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(
        days=jours
    )
    session.flush()


def test_le_conjoint_cree_depuis_geraldine_vient_apres_elle(
    session: SessionSql, client: TestClient
):
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    session.commit()

    reponse = client.post(
        f"/api/v1/personnes/{geraldine.id}/foyer/conjoint",
        json={"civilite": "M.", "nom": "VASSEUR", "prenom": "Pierre"},
    )
    assert reponse.status_code == 201
    pierre_id = reponse.json()["personne_id"]

    attendu = [str(geraldine.id), pierre_id]
    assert _ordre(client, geraldine.id) == attendu
    assert _ordre(client, uuid.UUID(pierre_id)) == attendu


def test_le_contact_rattache_vient_second_meme_s_il_est_plus_ancien(
    session: SessionSql, client: TestClient
):
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    _anciennete(session, pierre, 0)
    _anciennete(session, geraldine, 30)
    session.commit()

    reponse = client.post(
        f"/api/v1/personnes/{geraldine.id}/foyer/rattacher",
        json={"autre_personne_id": str(pierre.id)},
    )
    assert reponse.status_code == 200

    attendu = [str(geraldine.id), str(pierre.id)]
    assert _ordre(client, geraldine.id) == attendu
    assert _ordre(client, pierre.id) == attendu


def test_sans_premier_membre_l_ordre_retombe_sur_l_anciennete(
    session: SessionSql, client: TestClient
):
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    foyer = make_foyer(session, geraldine, pierre)
    assert foyer.premier_membre_id is None
    _anciennete(session, pierre, 0)
    _anciennete(session, geraldine, 30)
    session.commit()

    attendu = [str(pierre.id), str(geraldine.id)]
    assert _ordre(client, geraldine.id) == attendu
    assert _ordre(client, pierre.id) == attendu


def test_la_fiche_rend_membres_foyer_dans_l_ordre_du_foyer(
    session: SessionSql, client: TestClient
):
    """A premier, B porteur du bilan : `membres_bilan` garde le porteur en
    tete (ordre d'interpretation des cles positionnelles), `membres_foyer`
    suit l'ordre du foyer."""
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    foyer = make_foyer(session, geraldine, pierre)
    foyer.premier_membre_id = geraldine.id
    make_fiche_patrimoniale(session, pierre, {"liquidites": "10000"})
    session.commit()

    for ouverte in (geraldine, pierre):
        url = f"/api/v1/personnes/{ouverte.id}/fiche-patrimoniale"
        corps = client.get(url).json()
        assert corps["membres_bilan"][0]["personne_id"] == str(pierre.id)
        assert corps["membres_foyer"][0]["personne_id"] == str(geraldine.id)
        assert [m["personne_id"] for m in corps["membres_foyer"]] == [
            str(geraldine.id),
            str(pierre.id),
        ]
        # Même forme que `membres_bilan`.
        assert set(corps["membres_foyer"][0]) == set(corps["membres_bilan"][0])


def test_un_seul_membre_visible_rend_un_ordre_d_un_seul(
    session: SessionSql, client: TestClient
):
    """Périmètre : un membre d'un autre cabinet n'est pas rendu."""
    autre_cabinet = make_cabinet(session)
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    patrick = make_personne(
        session,
        cabinet_id=autre_cabinet.id,
        nom="Fabre",
        prenom="Patrick",
    )
    foyer = make_foyer(session, geraldine, patrick)
    foyer.premier_membre_id = patrick.id
    session.commit()

    assert _ordre(client, geraldine.id) == [str(geraldine.id)]


def _foyer(session: SessionSql, foyer_id: uuid.UUID) -> Foyer:
    session.expire_all()
    foyer = session.get(Foyer, foyer_id)
    assert foyer is not None
    return foyer


def test_un_foyer_d_un_membre_au_premier_deja_pose_cede_au_rattachement(
    session: SessionSql, client: TestClient
):
    """Un foyer seul peut porter un premier membre (migration d'avant, départ
    de l'autre) : le rattachement le remplace par la personne du chemin."""
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    foyer = make_foyer(session, patrick)
    foyer.premier_membre_id = patrick.id
    session.commit()

    reponse = client.post(
        f"/api/v1/personnes/{geraldine.id}/foyer/rattacher",
        json={"autre_personne_id": str(patrick.id)},
    )
    assert reponse.status_code == 200

    attendu = [str(geraldine.id), str(patrick.id)]
    assert _ordre(client, geraldine.id) == attendu
    assert _ordre(client, patrick.id) == attendu


def test_le_conjoint_cree_depuis_un_foyer_seul_prend_la_tete_meme_si_un_premier_etait_pose(
    session: SessionSql, client: TestClient
):
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    parti = make_personne(session, nom="Vasseur", prenom="Géraldine")
    foyer = make_foyer(session, patrick)
    foyer.premier_membre_id = parti.id
    session.commit()

    reponse = client.post(
        f"/api/v1/personnes/{patrick.id}/foyer/conjoint",
        json={"civilite": "M.", "nom": "VASSEUR", "prenom": "Pierre"},
    )
    assert reponse.status_code == 201
    assert _ordre(client, patrick.id)[0] == str(patrick.id)


def test_detacher_le_premier_membre_efface_le_premier_et_dissout_le_foyer(
    session: SessionSql, client: TestClient
):
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    foyer = make_foyer(session, geraldine, pierre)
    foyer.premier_membre_id = geraldine.id
    session.commit()

    assert client.delete(f"/api/v1/personnes/{geraldine.id}/foyer").status_code == 204

    assert _foyer(session, foyer.id).premier_membre_id is None
    assert _ordre(client, pierre.id) == []


def test_quitter_son_foyer_pour_un_autre_efface_le_premier_de_l_ancien(
    session: SessionSql, client: TestClient
):
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    patrick = make_personne(session, nom="Fabre", prenom="Patrick")
    ancien = make_foyer(session, geraldine, pierre)
    ancien.premier_membre_id = geraldine.id
    nouveau = make_foyer(session, patrick)
    session.commit()

    reponse = client.post(
        f"/api/v1/personnes/{geraldine.id}/foyer/rattacher",
        json={"autre_personne_id": str(patrick.id)},
    )
    assert reponse.status_code == 200

    # L'ancien foyer est dissous (Pierre reste seul) et n'a plus de premier.
    assert _foyer(session, ancien.id).premier_membre_id is None
    assert _foyer(session, nouveau.id).premier_membre_id == geraldine.id
    assert _ordre(client, patrick.id) == [str(geraldine.id), str(patrick.id)]


def test_le_put_de_la_fiche_rend_membres_foyer_dans_l_ordre_du_foyer(
    session: SessionSql, client: TestClient
):
    geraldine = make_personne(session, nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, nom="Vasseur", prenom="Pierre")
    # Pierre le plus ancien : le premier PUT (sans volet commun) vide son
    # bilan, et la référence retombe alors sur l'ancienneté. Sans date posée,
    # elle se jouait à l'identifiant, au hasard.
    _anciennete(session, pierre, 0)
    _anciennete(session, geraldine, 30)
    foyer = make_foyer(session, geraldine, pierre)
    foyer.premier_membre_id = geraldine.id
    make_fiche_patrimoniale(session, pierre, {"liquidites": "10000"})
    session.commit()

    for ouverte in (geraldine, pierre):
        corps = client.put(
            f"/api/v1/personnes/{ouverte.id}/fiche-patrimoniale",
            json={**version_lue(client, ouverte.id), "donnees": {"notes": "x"}},
        ).json()
        assert [m["personne_id"] for m in corps["membres_foyer"]] == [
            str(geraldine.id),
            str(pierre.id),
        ]
        assert corps["membres_bilan"][0]["personne_id"] == str(pierre.id)
