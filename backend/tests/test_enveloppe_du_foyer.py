"""L'enveloppe client du foyer : chaque pièce signée par l'un, l'autre ou
les deux.

Ce que ces tests tiennent : le DER de l'autre membre visible est un attendu de
l'enveloppe ; un document client d'un membre part dans l'enveloppe de
l'autre, rien d'autre de lui ; un signataire hors du dossier est refusé ; le
refus LCB-FT se lit sur chaque titulaire d'un document ; un DER signé par les
deux se lit chez chacun, même après la séparation.

Personnages du roster fictif fermé : Jules Gauthier, Martine Sauvage, Serge
Clement.
"""

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.reglementaire import EnveloppeSignature, SignataireDocument
from app.services.signature_electronique import titre_du_document
from tests.factories import make_foyer, make_personne
from tests.test_enveloppe_signature import (  # noqa: F401 (fixtures)
    ECHEANCE,
    _document,
    prestataire,
    stockage_muet,
)


@pytest.fixture
def foyer(session: SessionSql) -> tuple[Personne, Personne]:
    """Jules porte le dossier, Martine est l'autre membre visible."""
    jules = make_personne(session, statut="prospect", nom="Gauthier", prenom="Jules")
    martine = make_personne(session, statut="prospect", nom="Sauvage", prenom="Martine")
    make_foyer(session, jules, martine)
    session.commit()
    return jules, martine


def _signataire(personne: Personne) -> dict:
    return {
        "personne_id": str(personne.id),
        "nom": f"{personne.prenom} {personne.nom.upper()}",
        "email": personne.email,
    }


def _corps(signataires: list[Personne], documents: list[tuple[str, list[Personne]]]) -> dict:
    return {
        "nom": "Conformité client - Jules GAUTHIER",
        "expire_le": ECHEANCE,
        "signataires": [_signataire(p) for p in signataires],
        "documents": [
            {"document_id": d, "signataires": [str(p.id) for p in qui]}
            for d, qui in documents
        ],
    }


def _candidats(client: TestClient, personne: Personne) -> list[dict]:
    r = client.get(
        f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
    )
    assert r.status_code == 200, r.text
    return r.json()["attendus"]


def _envoyer(client: TestClient, personne: Personne, corps: dict):
    return client.post(f"/api/v1/personnes/{personne.id}/enveloppes-signature", json=corps)


def test_les_candidats_du_foyer_portent_le_der_de_muriel(
    client: TestClient, session: SessionSql, foyer, stockage_muet
) -> None:
    jules, martine = foyer
    der = _document(client, martine.id, "der")

    lignes = {
        a["type"]: a for a in _candidats(client, jules) if a["personne_id"] == str(martine.id)
    }

    assert list(lignes) == ["der"]
    assert lignes["der"]["libelle"] == f"{titre_du_document('der')} · Martine SAUVAGE"
    assert (lignes["der"]["etat"], lignes["der"]["document_id"]) == ("pret", der)


def test_le_der_de_joel_signe_par_les_deux(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire
) -> None:
    jules, martine = foyer
    der = _document(client, jules.id, "der")

    r = _envoyer(client, jules, _corps([jules, martine], [(der, [jules, martine])]))

    assert r.status_code == 201, r.text
    enveloppe_id = r.json()["id"]
    clients = [
        s.personne_id
        for s in session.execute(
            sa.select(SignataireDocument)
            .where(
                SignataireDocument.document_genere_id == der,
                SignataireDocument.personne_id.is_not(None),
            )
            .order_by(SignataireDocument.ordre)
        ).scalars()
    ]
    assert clients == [jules.id, martine.id]

    def _lu_chez_muriel() -> None:
        r = client.get(f"/api/v1/personnes/{martine.id}/enveloppes-signature")
        assert r.status_code == 200, r.text
        assert enveloppe_id in [e["id"] for e in r.json()["elements"]]
        r = client.get(f"/api/v1/personnes/{martine.id}/documents-reglementaires")
        assert r.status_code == 200, r.text
        assert der in [d["id"] for d in r.json()["elements"]]

    _lu_chez_muriel()
    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204
    _lu_chez_muriel()


def test_le_der_de_muriel_part_dans_l_enveloppe_de_joel(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire
) -> None:
    jules, martine = foyer
    der = _document(client, jules.id, "der")
    der_muriel = _document(client, martine.id, "der")

    r = _envoyer(client, jules, _corps(
        [jules, martine], [(der, [jules]), (der_muriel, [martine])],
    ))

    assert r.status_code == 201, r.text
    assert [d["type"] for d in r.json()["documents"]] == ["der", "der"]


def test_un_document_non_client_de_muriel_reste_refuse(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire
) -> None:
    jules, martine = foyer
    der = _document(client, jules.id, "der")
    lcb_muriel = _document(client, martine.id, "rapport_lcb_ft")

    r = _envoyer(client, jules, _corps(
        [jules, martine], [(der, [jules]), (lcb_muriel, [martine])],
    ))

    assert r.status_code == 422, r.text
    assert r.json()["erreur"]["code"] == "champs_invalides"
    assert lcb_muriel in r.json()["erreur"]["details"]["documents"]


def test_signataire_hors_du_foyer_refuse(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire
) -> None:
    jules, _ = foyer
    serge = make_personne(session, statut="prospect", nom="Clement", prenom="Serge")
    session.commit()
    der = _document(client, jules.id, "der")

    r = _envoyer(client, jules, _corps([jules, serge], [(der, [jules, serge])]))

    assert r.status_code == 422, r.text
    erreur = r.json()["erreur"]
    assert erreur["code"] == "signataire_hors_du_dossier"
    assert erreur["message"] == (
        "Serge CLEMENT n'est ni le client, ni son représentant, ni un membre "
        "de son foyer : il ne signe pas ce dossier."
    )
    session.expire_all()
    assert session.execute(
        sa.select(sa.func.count()).select_from(EnveloppeSignature)
        .where(EnveloppeSignature.personne_id == jules.id)
    ).scalar_one() == 0
    assert prestataire["demandes"] == []


def test_refus_lcbft_de_muriel_bloque_son_der(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire
) -> None:
    from tests.test_blocages_lcbft import REFUS, _controle

    jules, martine = foyer
    der_muriel = _document(client, martine.id, "der")
    _controle(client, martine.id, REFUS)

    r = _envoyer(client, jules, _corps([jules, martine], [(der_muriel, [martine])]))

    assert r.status_code == 409, r.text
    assert r.json()["erreur"]["code"] == "refus_lcbft"
    # L'enveloppe est celle de Jules, le message nomme Martine.
    assert r.json()["erreur"]["message"].startswith("Martine SAUVAGE : ")
    assert prestataire["demandes"] == []
