"""Toute écriture serveur du bilan passe par le foyer.

Le bilan d'un foyer est PARTAGÉ : la fiche servie à un membre mêle ses clés
personnelles et les clés communes du membre de référence. L'écriture de la
fiche et les gabarits réglementaires résolvent le foyer : ce qui compte
n'est pas ce qui est en base, c'est ce que la fiche SERT au conseiller.

Personnages du roster fictif fermé :
Géraldine et Pierre Vasseur.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale
from tests.factories import (
    make_fiche_patrimoniale,
    make_foyer,
    make_prospect_avec_opportunite,
)


# --- Le décor : un foyer, deux membres, un bilan porté par Géraldine --------


def _couple(session: SessionSql) -> tuple:
    """Géraldine (cliente, avec son rendez-vous) et Pierre, un seul foyer."""
    geraldine, opportunite = make_prospect_avec_opportunite(
        session, nom="Vasseur", prenom="Géraldine", statut_personne="prospect"
    )
    pierre, opportunite_pierre = make_prospect_avec_opportunite(
        session, nom="Vasseur", prenom="Pierre", statut_personne="prospect"
    )
    make_foyer(session, geraldine, pierre)
    return geraldine, pierre, opportunite_pierre


def _fiche(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _ligne_propre(session: SessionSql, personne_id: uuid.UUID) -> dict:
    session.expire_all()
    ligne = session.get(FichePatrimoniale, personne_id)
    return dict(ligne.donnees or {}) if ligne is not None else {}










def test_l_adresse_saisie_d_UN_COTE_se_lit_de_L_AUTRE(
    session: SessionSql, client: TestClient
) -> None:
    """Les coordonnées du foyer sont les mêmes et LIÉES entre deux personnes
    d'un foyer.

    Elles étaient personnelles : le conseiller corrigeait l'adresse sur une
    fiche et l'autre continuait d'afficher l'ancienne, sous une carte qui
    s'appelle pourtant « Coordonnées du foyer ». Le déménagement d'un ménage
    se saisissait donc deux fois, ou une seule et à moitié.
    """
    geraldine, pierre, _ = _couple(session)

    avant = _fiche(client, geraldine.id)
    ecriture = client.put(
        f"/api/v1/personnes/{geraldine.id}/fiche-patrimoniale",
        json={
            "donnees": {
                **avant["donnees"],
                "adresse": "47 rue Vivienne",
                "codePostal": "75002",
                "ville": "Paris",
            },
            "updated_at": avant["updated_at"],
            "bilan_personne_id": avant.get("bilan_personne_id"),
        },
    )
    assert ecriture.status_code == 200, ecriture.text

    vue_de_pierre = _fiche(client, pierre.id)["donnees"]
    assert vue_de_pierre["adresse"] == "47 rue Vivienne"
    assert vue_de_pierre["codePostal"] == "75002"
    assert vue_de_pierre["ville"] == "Paris"

    # ET DANS L'AUTRE SENS : le déménagement saisi par le conjoint fait foi
    # pour les deux. « Liées » veut dire que la dernière saisie gagne, quelle
    # que soit la porte par laquelle elle est entrée.
    avant_pierre = _fiche(client, pierre.id)
    client.put(
        f"/api/v1/personnes/{pierre.id}/fiche-patrimoniale",
        json={
            "donnees": {**avant_pierre["donnees"], "ville": "Bordeaux"},
            "updated_at": avant_pierre["updated_at"],
            "bilan_personne_id": avant_pierre.get("bilan_personne_id"),
        },
    )
    assert _fiche(client, geraldine.id)["donnees"]["ville"] == "Bordeaux"


# --- Corollaire : la garde anti-conflit lisait la mauvaise ligne -----------


# --- La proposition elle-même : ce qui est déjà en place ------------------


# --- Le canal public : une clé personnelle reste personnelle ---------------


# --- Les gabarits réglementaires ------------------------------------------


def test_les_gabarits_impriment_le_bilan_du_foyer(
    client: TestClient, session: SessionSql
) -> None:
    """Un DER ou un rapport d'adéquation produit sur la fiche du conjoint
    lisait la ligne propre : il imprimait un bilan vide dans un document
    opposable en cas de contrôle."""
    from app.models.organisation import Utilisateur
    from tests.socle import ID_UTILISATEUR_DEV
    from app.services.reglementaire import variables_de_rendu

    geraldine, pierre, _ = _couple(session)
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "350000"})
    utilisateur = session.get(Utilisateur, ID_UTILISATEUR_DEV)

    variables = variables_de_rendu(session, utilisateur, pierre.id, pierre)

    assert variables["fiche"]["liquidites"] == "350000"


# --- Le verrou optimiste du PUT face aux écritures machine ---------------


