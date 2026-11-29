"""L'aperçu de travail du bilan.

Le conseiller regarde le bilan tel qu'il sortira AVANT de le générer, et
c'est le seul endroit où le document dit ce qui lui manque encore (côté
conseiller seulement). Rien n'est créé, rien n'est stocké : c'est une
lecture.
"""

import uuid
from datetime import date

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import DocumentGenere
from tests.factories import (
    make_fiche_patrimoniale, make_foyer, make_personne,
)
from tests.test_rapport_bilan import _bilan_dense


def _foyer(session: SessionSql, donnees: dict):
    personne = make_personne(
        session, nom="Vasseur", prenom="Géraldine", statut="client"
    )
    session.flush()
    if donnees:
        make_fiche_patrimoniale(session, personne, donnees)
    # Sa date de naissance vient de SA ligne CRM : le bloc saisi chez sa
    # conjointe ne la reporte pas (`_ETAT_CIVIL_SAISI_CHEZ_LE_CONJOINT`).
    conjoint = make_personne(
        session, nom="Vasseur", prenom="Pierre", statut="client",
        date_naissance=date(1969, 9, 18),
    )
    make_foyer(session, personne, conjoint)
    session.flush()
    return personne


def _apercu(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(
        f"/api/v1/personnes/{personne_id}/bilan-patrimonial/apercu"
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_l_apercu_rend_le_document_tel_qu_il_sortira(
    client: TestClient, session: SessionSql
) -> None:
    personne = _foyer(session, _bilan_dense())

    contenu = _apercu(client, personne.id)["contenu_html"]

    assert "Géraldine et Pierre VASSEUR" in contenu
    assert "Votre situation patrimoniale" in contenu
    assert "RP Lyon 6e" in contenu


def test_l_apercu_porte_le_bloc_de_completude(
    client: TestClient, session: SessionSql
) -> None:
    """C'est sa raison d'être : le conseiller voit ce qui manque avant de
    faire signer, pas après."""
    donnees = _bilan_dense()
    donnees["objectifs"] = []
    personne = _foyer(session, donnees)

    contenu = _apercu(client, personne.id)["contenu_html"]

    assert "Ce qui reste à compléter" in contenu
    assert "Objectifs du client" in contenu


def test_un_bilan_complet_n_affiche_pas_le_bloc(
    client: TestClient, session: SessionSql
) -> None:
    """Un encadré « rien ne manque » est un encadré de trop."""
    personne = _foyer(session, _bilan_dense())

    contenu = _apercu(client, personne.id)["contenu_html"]

    assert "Ce qui reste à compléter" not in contenu


def test_l_apercu_ne_cree_aucun_document(
    client: TestClient, session: SessionSql
) -> None:
    """Une lecture, pas un geste : sinon regarder son bilan verrouillerait
    le type (un second document actif est refusé) et il faudrait
    l'annuler pour le générer vraiment."""
    personne = _foyer(session, _bilan_dense())

    _apercu(client, personne.id)

    documents = session.execute(
        sa.select(DocumentGenere).where(DocumentGenere.personne_id == personne.id)
    ).scalars().all()
    assert documents == []


def test_le_document_genere_reste_sans_le_bloc(
    client: TestClient, session: SessionSql
) -> None:
    """La même personne, les deux chemins : l'aperçu le dit, le document
    signé jamais."""
    donnees = _bilan_dense()
    donnees["objectifs"] = []
    personne = _foyer(session, donnees)

    apercu = _apercu(client, personne.id)["contenu_html"]
    genere = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "bilan_patrimonial"},
    ).json()["contenu_html"]

    assert "Ce qui reste à compléter" in apercu
    assert "Ce qui reste à compléter" not in genere


def test_une_fiche_vide_s_apercoit_aussi(
    client: TestClient, session: SessionSql
) -> None:
    """On génère toujours, on signale ce qui manque : c'est justement le
    cas où l'aperçu sert le plus."""
    personne = _foyer(session, {})

    contenu = _apercu(client, personne.id)["contenu_html"]

    assert "Ce qui reste à compléter" in contenu
    assert "Objectifs du client" in contenu


def test_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    reponse = client.get(
        f"/api/v1/personnes/{uuid.uuid4()}/bilan-patrimonial/apercu"
    )

    assert reponse.status_code == 404


# --- Ce qui manque, nommé ET adressable-------------------------------


def test_chaque_manque_porte_une_cle_et_un_libelle(
    client: TestClient, session: SessionSql
) -> None:
    """L'écran ouvre l'éditeur du bloc incomplet : il lui faut une CLÉ, pas
    une phrase. « Objectifs du client » se lit, `objectifs` se branche."""
    donnees = _bilan_dense()
    donnees["objectifs"] = []
    personne = _foyer(session, donnees)

    manques = _apercu(client, personne.id)["manques"]

    assert {"cle": "objectifs", "libelle": "Objectifs du client"} in manques
    assert all(set(manque) == {"cle", "libelle"} for manque in manques)


def test_une_fiche_vide_manque_de_tout_dans_l_ordre_du_rendez_vous(
    client: TestClient, session: SessionSql
) -> None:
    """L'ordre est celui du rendez-vous : on ne fait pas remonter les
    objectifs avant de savoir ce que le client gagne."""
    personne = _foyer(session, {})

    manques = _apercu(client, personne.id)["manques"]

    # Un bloc d'actifs vide ne manque pas.
    assert [manque["cle"] for manque in manques] == [
        "etat_civil", "objectifs",
    ]
    assert "de Géraldine VASSEUR" in manques[0]["libelle"]
    assert "de Pierre VASSEUR" in manques[0]["libelle"]


def test_l_etat_civil_vide_du_conjoint_manque(
    client: TestClient, session: SessionSql
) -> None:
    """Pas de « Le bilan est complet » quand le PDF imprimerait pour le
    conjoint « Né(e) le - / Nationalité - ». La vérification couvre les deux
    membres du foyer, comme le document."""
    donnees = _bilan_dense()
    donnees["personne1"].update(nom="Mercier", prenom="Claude")
    donnees.pop("personne2")
    personne = make_personne(session, nom="Mercier", prenom="Claude", statut="client")
    session.flush()
    make_fiche_patrimoniale(session, personne, donnees)
    conjointe = make_personne(session, nom="Rocher", prenom="Eliane", statut="client")
    make_foyer(session, personne, conjointe)
    session.flush()

    assert _apercu(client, personne.id)["manques"] == [
        {"cle": "etat_civil", "libelle": "État civil d'Eliane ROCHER"},
    ]


def test_un_bilan_complet_ne_manque_de_rien(
    client: TestClient, session: SessionSql
) -> None:
    personne = _foyer(session, _bilan_dense())

    assert _apercu(client, personne.id)["manques"] == []


# --- Le PDF d'aperçu, avant toute signature -------------------------------

