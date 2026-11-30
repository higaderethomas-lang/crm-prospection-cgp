"""La carte « D'après les pièces déposées » : Valider ou Refuser.

Le besoin : une adresse lue sur une pièce doit pouvoir se valider (et
remplacer l'existante) ou se refuser, comme toute information lue dans les
pièces du dossier.

- l'adresse lue sur un justificatif (ou un avis) devient UNE proposition
  écrivable : rue, code postal et ville ensemble, qui remplacent l'adresse
  du domicile (celle du foyer) à la validation ;
- la liste ne sert plus ce qui n'a aucun champ sur la fiche (date du
  document...) : stocké, jamais montré ;
- une valeur identique à la fiche ne se propose pas ;
- un refus ne revient pas à la relecture.

Personnages fictifs : Laurent Chevalier, Nathalie et Pierre Roussel.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Personne
from app.models.depot import PropositionExtraction
from app.models.reglementaire import PieceDossier
from app.routers import depot
from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

FACTURE = {
    "adresse": "99, RUE DE CLIGNANCOURT",
    "code_postal": "75018",
    "ville": "PARIS",
    "date_document": "2026-04-19",
}


def _piece(session: SessionSql, personne, type_piece="justificatif_domicile") -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne.id,
        type="autre",
        type_piece=type_piece,
        nom_fichier="Facture_nouveau_logement.pdf",
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10,
        mime="application/pdf",
    )
    session.add(piece)
    session.flush()
    return piece


def _poser(session, personne, champs, type_piece="justificatif_domicile", piece=None):
    piece = piece or _piece(session, personne, type_piece)
    depot._poser_propositions(
        session, None, piece.id, personne.id, piece.type_piece, dict(champs)
    )
    return piece


def _liste(client: TestClient, personne) -> list[dict]:
    reponse = client.get(f"/api/v1/personnes/{personne.id}/propositions-extraction")
    assert reponse.status_code == 200, reponse.text
    return [e for e in reponse.json()["elements"] if e["statut"] == "proposee"]


def _chevalier(session: SessionSql) -> Personne:
    personne = make_personne(session, statut="client", nom="Chevalier", prenom="Laurent")
    personne.adresse, personne.code_postal, personne.ville = (
        "12 rue de la Paix", "75002", "Paris",
    )
    make_fiche_patrimoniale(
        session, personne,
        {"adresse": "12 rue de la Paix", "codePostal": "75002", "ville": "Paris"},
    )
    return personne


def test_l_adresse_d_un_justificatif_se_propose_en_une_ligne_ecrivable(
    client: TestClient, session: SessionSql
) -> None:
    personne = _chevalier(session)
    _poser(session, personne, FACTURE)

    elements = _liste(client, personne)
    assert [(e["champ"], e["champ_cible"]) for e in elements] == [("adresse", True)]
    (adresse,) = elements
    assert adresse["valeur"] == "99, RUE DE CLIGNANCOURT, 75018 PARIS"
    # Ce que la validation remplacera, pour que le CGP le sache.
    assert adresse["valeur_actuelle"] == "12 rue de la Paix, 75002 Paris"


def test_valider_remplace_les_trois_champs_du_domicile(
    client: TestClient, session: SessionSql
) -> None:
    personne = _chevalier(session)
    _poser(session, personne, FACTURE)
    (adresse,) = _liste(client, personne)

    reponse = client.post(f"/api/v1/propositions-extraction/{adresse['id']}/accepter")
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "acceptee"

    session.expire_all()
    donnees = session.get(FichePatrimoniale, personne.id).donnees
    assert (donnees["adresse"], donnees["codePostal"], donnees["ville"]) == (
        "99, RUE DE CLIGNANCOURT", "75018", "PARIS",
    )
    relue = session.get(Personne, personne.id)
    assert (relue.adresse, relue.code_postal, relue.ville) == (
        "99, RUE DE CLIGNANCOURT", "75018", "PARIS",
    )
    assert _liste(client, personne) == []


def test_pour_un_couple_l_adresse_validee_est_celle_du_foyer(
    client: TestClient, session: SessionSql
) -> None:
    """Le domicile est partagé. Validée depuis la pièce de Pierre,
    l'adresse se lit sur la fiche de Nathalie."""
    nathalie = make_personne(session, statut="client", nom="Roussel", prenom="Nathalie")
    pierre = make_personne(session, statut="client", nom="Roussel", prenom="Pierre")
    make_foyer(session, nathalie, pierre)
    _poser(session, pierre, FACTURE)
    (adresse,) = _liste(client, pierre)

    assert client.post(
        f"/api/v1/propositions-extraction/{adresse['id']}/accepter"
    ).status_code == 200

    for membre in (nathalie, pierre):
        fiche = client.get(f"/api/v1/personnes/{membre.id}/fiche-patrimoniale").json()
        donnees = fiche["donnees"]
        assert (donnees["adresse"], donnees["codePostal"], donnees["ville"]) == (
            "99, RUE DE CLIGNANCOURT", "75018", "PARIS",
        ), membre.prenom
        # Les colonnes suivent aussi chez le conjoint : le contrôle d'adresse
        # des pièces les lit.
        session.expire_all()
        relu = session.get(Personne, membre.id)
        assert (relu.adresse, relu.code_postal, relu.ville) == (
            "99, RUE DE CLIGNANCOURT", "75018", "PARIS",
        ), membre.prenom


def test_la_rue_seule_se_propose_seule_et_ne_vide_pas_le_reste(
    client: TestClient, session: SessionSql
) -> None:
    personne = _chevalier(session)
    _poser(session, personne, {"adresse": "99, RUE DE CLIGNANCOURT"})
    (adresse,) = _liste(client, personne)
    assert adresse["valeur"] == "99, RUE DE CLIGNANCOURT"

    client.post(f"/api/v1/propositions-extraction/{adresse['id']}/accepter")
    session.expire_all()
    donnees = session.get(FichePatrimoniale, personne.id).donnees
    assert (donnees["adresse"], donnees["codePostal"], donnees["ville"]) == (
        "99, RUE DE CLIGNANCOURT", "75002", "Paris",
    )


def test_refuser_l_ecarte_et_elle_ne_revient_pas_a_la_relecture(
    client: TestClient, session: SessionSql
) -> None:
    personne = _chevalier(session)
    piece = _poser(session, personne, FACTURE)
    (adresse,) = _liste(client, personne)

    reponse = client.post(f"/api/v1/propositions-extraction/{adresse['id']}/refuser")
    assert reponse.status_code == 200
    session.expire_all()
    assert session.get(FichePatrimoniale, personne.id).donnees["adresse"] == "12 rue de la Paix"

    # La même pièce relue : le refus tient.
    _poser(session, personne, FACTURE, piece=piece)
    assert _liste(client, personne) == []


def test_une_ligne_de_tableau_refusee_ne_revient_pas_a_la_relecture(
    client: TestClient, session: SessionSql
) -> None:
    """Le refus vaut aussi pour une ligne (une société lue sur un Kbis)."""
    personne = _chevalier(session)
    piece = _poser(
        session, personne,
        {"nomSociete": "Oaktree SAS", "formeSociete": "SAS"}, type_piece="kbis",
    )
    (societe,) = _liste(client, personne)
    assert societe["champ"] == "societes"
    client.post(f"/api/v1/propositions-extraction/{societe['id']}/refuser")

    _poser(
        session, personne,
        {"nomSociete": "Oaktree SAS", "formeSociete": "SAS"}, piece=piece,
    )
    assert _liste(client, personne) == []


def test_une_information_se_stocke_sur_chaque_piece(
    client: TestClient, session: SessionSql
) -> None:
    """Plus servie, elle n'est plus tranchée : dédoublonnée sur la personne,
    elle manquerait à la pièce suivante."""
    personne = _chevalier(session)
    premiere = _poser(session, personne, {"date_document": "2026-04-19"})
    seconde = _poser(session, personne, {"date_document": "2026-04-19"})
    for piece in (premiere, seconde):
        assert session.execute(
            sa.select(PropositionExtraction.champ).where(
                PropositionExtraction.piece_id == piece.id
            )
        ).scalars().all() == ["date_document"]


def test_une_information_sans_champ_n_est_pas_listee_mais_reste_stockee(
    client: TestClient, session: SessionSql
) -> None:
    personne = _chevalier(session)
    piece = _poser(session, personne, {"date_document": "2026-04-19"})

    assert _liste(client, personne) == []
    stockees = session.execute(
        sa.select(PropositionExtraction.champ).where(
            PropositionExtraction.piece_id == piece.id
        )
    ).scalars().all()
    assert stockees == ["date_document"]


def test_une_adresse_identique_a_la_fiche_ne_se_propose_pas(
    client: TestClient, session: SessionSql
) -> None:
    """La même adresse écrite autrement (capitales) : rien à valider."""
    personne = _chevalier(session)
    _poser(
        session, personne,
        {"adresse": "12 RUE DE LA PAIX", "code_postal": "75002", "ville": "PARIS"},
    )
    assert _liste(client, personne) == []


def test_une_valeur_devenue_identique_sur_la_fiche_n_est_plus_listee(
    client: TestClient, session: SessionSql
) -> None:
    """Le CGP a saisi la valeur lue entre-temps : la carte n'a plus rien à
    lui faire valider."""
    personne = _chevalier(session)
    _poser(session, personne, FACTURE)
    make_fiche_patrimoniale(
        session, personne,
        {"adresse": "99 rue de Clignancourt", "codePostal": "75018", "ville": "Paris"},
    )
    assert _liste(client, personne) == []


def test_l_adresse_d_un_avis_se_propose_aussi_en_une_ligne(
    client: TestClient, session: SessionSql
) -> None:
    personne = _chevalier(session)
    _poser(
        session, personne,
        {"adresse": "99 rue de Clignancourt", "codePostal": "75018", "ville": "Paris",
         "nbPartsSaisi": "2"},
        type_piece="avis_imposition",
    )
    par_champ = {e["champ"]: e for e in _liste(client, personne)}
    # Les parts de l'avis visent `nbPartsSaisi`.
    assert set(par_champ) == {"adresse", "nbPartsSaisi"}
    assert par_champ["adresse"]["valeur"] == "99 rue de Clignancourt, 75018 Paris"
