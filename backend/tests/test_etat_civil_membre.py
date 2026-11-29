"""L'état civil d'un membre écrit sur SA ligne seule.

L'écran du foyer est chargé sur le porteur du bilan ; l'état civil de
l'autre membre s'y saisit aussi. Écrit par le `PUT` complet de l'écran, il
partirait sur la ligne du porteur. La route étroite
`PUT .../fiche-patrimoniale/etat-civil` l'écrit sur la ligne propre du
membre, avec un verrou optimiste qui ne regarde que cette ligne : les deux
autosaves ne se périment pas l'un l'autre.

Roster fictif fermé : Géraldine Vasseur (porteur) et Martine Sauvage.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from tests.factories import (
    make_fiche_patrimoniale,
    make_foyer,
    make_personne,
    version_lue,
)


def _foyer(session: SessionSql) -> tuple:
    """Géraldine porte le bilan (seul bilan commun rempli) ; Martine a déjà
    sa ligne, avec son état civil."""
    geraldine = make_personne(
        session, statut="client", nom="Vasseur", prenom="Géraldine"
    )
    martine = make_personne(session, statut="client", nom="Sauvage", prenom="M.")
    make_foyer(session, geraldine, martine)
    make_fiche_patrimoniale(
        session,
        geraldine,
        {"personne1": {"nom": "Vasseur", "prenom": "Géraldine"}, "tmi": "30%"},
    )
    make_fiche_patrimoniale(
        session, martine, {"personne1": {"nom": "Sauvage", "prenom": "M."}}
    )
    return geraldine, martine


def _propre(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale?propre=true"
    )
    assert reponse.status_code == 200
    return reponse.json()


def _etat_civil(
    client: TestClient, personne_id: uuid.UUID, personne1: dict, updated_at
):
    return client.put(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale/etat-civil",
        json={"personne1": personne1, "updated_at": updated_at},
    )


def test_l_etat_civil_de_muriel_s_ecrit_sur_sa_ligne_seule(
    client: TestClient, session: SessionSql
) -> None:
    geraldine, martine = _foyer(session)
    servie = client.get(f"/api/v1/personnes/{martine.id}/fiche-patrimoniale").json()
    assert servie["bilan_personne_id"] == str(geraldine.id)
    avant_porteur = _propre(client, geraldine.id)
    lue = _propre(client, martine.id)

    personne1 = {"nom": "Sauvage", "prenom": "Martine", "profession": "Banquière"}
    reponse = _etat_civil(client, martine.id, personne1, lue["updated_at"])

    assert reponse.status_code == 200
    assert reponse.json()["personne1"] == personne1
    relue = _propre(client, martine.id)
    assert relue["donnees"]["personne1"] == personne1
    assert reponse.json()["updated_at"] == relue["updated_at"]
    assert relue["updated_at"] != lue["updated_at"]
    porteur = _propre(client, geraldine.id)
    assert porteur["updated_at"] == avant_porteur["updated_at"]
    assert porteur["donnees"] == avant_porteur["donnees"]


def test_une_premiere_ecriture_sans_ligne_se_fait_sur_version_nulle(
    client: TestClient, session: SessionSql
) -> None:
    """Un membre sans ligne de bilan : la version lue est nulle, c'est elle
    qu'on renvoie, et la ligne naît avec l'état civil."""
    geraldine = make_personne(
        session, statut="client", nom="Vasseur", prenom="Géraldine"
    )
    martine = make_personne(session, statut="client", nom="Sauvage", prenom="Martine")
    make_foyer(session, geraldine, martine)
    make_fiche_patrimoniale(session, geraldine, {"tmi": "30%"})
    assert _propre(client, martine.id)["updated_at"] is None

    reponse = _etat_civil(client, martine.id, {"prenom": "Martine"}, None)

    assert reponse.status_code == 200
    assert reponse.json()["updated_at"] is not None
    assert _propre(client, martine.id)["donnees"]["personne1"] == {"prenom": "Martine"}


def test_l_autosave_du_porteur_ne_perime_pas_l_etat_civil_du_conjoint(
    client: TestClient, session: SessionSql
) -> None:
    geraldine, martine = _foyer(session)
    lue = _propre(client, martine.id)

    porteur = client.put(
        f"/api/v1/personnes/{geraldine.id}/fiche-patrimoniale",
        json={
            **version_lue(client, geraldine.id),
            "donnees": {"personne1": {"nom": "Vasseur", "prenom": "Géraldine"}, "tmi": "41%"},
        },
    )
    assert porteur.status_code == 200

    reponse = _etat_civil(
        client, martine.id, {"nom": "Sauvage", "prenom": "Martine"}, lue["updated_at"]
    )
    assert reponse.status_code == 200


def test_l_etat_civil_du_conjoint_ne_perime_pas_le_porteur(
    client: TestClient, session: SessionSql
) -> None:
    geraldine, martine = _foyer(session)
    version_porteur = version_lue(client, geraldine.id)

    reponse = _etat_civil(
        client,
        martine.id,
        {"nom": "Sauvage", "prenom": "Martine"},
        _propre(client, martine.id)["updated_at"],
    )
    assert reponse.status_code == 200

    porteur = client.put(
        f"/api/v1/personnes/{geraldine.id}/fiche-patrimoniale",
        json={
            **version_porteur,
            "donnees": {"personne1": {"nom": "Vasseur", "prenom": "Géraldine"}, "tmi": "41%"},
        },
    )
    assert porteur.status_code == 200


def test_une_version_perimee_de_muriel_est_refusee(
    client: TestClient, session: SessionSql
) -> None:
    _, martine = _foyer(session)
    lue = _propre(client, martine.id)
    premiere = _etat_civil(
        client, martine.id, {"nom": "Sauvage", "prenom": "Martine"}, lue["updated_at"]
    )
    assert premiere.status_code == 200

    refus = _etat_civil(
        client,
        martine.id,
        {"nom": "Sauvage", "prenom": "M."},
        lue["updated_at"],
    )

    assert refus.status_code == 409
    assert refus.json()["erreur"]["code"] == "fiche_perimee"
    assert _propre(client, martine.id)["donnees"]["personne1"]["prenom"] == "Martine"


def test_le_prenom_corrige_descend_sur_la_ligne_crm(
    client: TestClient, session: SessionSql
) -> None:
    geraldine, martine = _foyer(session)
    reponse = _etat_civil(
        client,
        martine.id,
        {
            "nom": "Sauvage",
            "prenom": "Martine",
            "email": "martine.sauvage@example.com",
            "dateNaissance": "12/09/1958",
            "profession": "Banquière",
        },
        _propre(client, martine.id)["updated_at"],
    )
    assert reponse.status_code == 200

    session.refresh(martine)
    assert martine.prenom == "Martine"
    assert martine.email == "martine.sauvage@example.com"
    assert martine.date_naissance.isoformat() == "1958-09-12"
    assert martine.profession == "Banquière"
    # Le porteur n'en reçoit rien.
    session.refresh(geraldine)
    assert geraldine.prenom == "Géraldine"
    assert geraldine.email != "martine.sauvage@example.com"


def test_le_put_complet_garde_ses_miroirs(
    client: TestClient, session: SessionSql
) -> None:
    """L'extraction des miroirs ne change rien au `PUT` complet (les tests
    d'origine sont dans `test_fiche_patrimoniale.py`)."""
    geraldine, _ = _foyer(session)
    reponse = client.put(
        f"/api/v1/personnes/{geraldine.id}/fiche-patrimoniale",
        json={
            **version_lue(client, geraldine.id),
            "donnees": {
                "personne1": {
                    "nom": "Vasseur",
                    "prenom": "Geraldine",
                    "telephone": "06 12 34 56 78",
                },
                "tmi": "30%",
                "ville": "Lyon",
            },
        },
    )
    assert reponse.status_code == 200
    session.refresh(geraldine)
    assert geraldine.prenom == "Geraldine"
    assert geraldine.telephone
    assert geraldine.ville == "Lyon"


def test_une_societe_n_a_pas_d_etat_civil(
    client: TestClient, session: SessionSql
) -> None:
    dirigeant = make_personne(session, nom="Sauvage", prenom="Martine")
    societe = Personne(
        cabinet_id=dirigeant.cabinet_id,
        conseiller_id=dirigeant.conseiller_id,
        statut="prospect",
        nature="morale",
        nom="Bellerive Gestion",
        dirigeant_id=dirigeant.id,
    )
    session.add(societe)
    session.flush()

    reponse = _etat_civil(client, societe.id, {"nom": "Sauvage"}, None)

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "personne_morale"
