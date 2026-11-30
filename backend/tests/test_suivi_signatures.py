"""Suivi des signatures (`GET /signatures/suivi`) : les documents de
conformité client partis en signature, en cours ou signés récemment,
« Relancer » proposé après 5 jours sans réponse, et la relance de
l'enveloppe servie par la ligne."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.emails import EmailProgramme
from app.models.reglementaire import EnveloppeSignature, SignataireDocument
from app.services.horloge import aujourdhui_paris
from tests.factories import make_cabinet, make_foyer, make_personne, make_utilisateur
from tests.test_enveloppe_signature import _document, prestataire, stockage_muet  # noqa: F401
from tests.test_mail_manuel import boite_connectee, envoyeur, google_configure  # noqa: F401

pytestmark = pytest.mark.usefixtures("cabinet_dev_vierge")

URL = "/api/v1/signatures/suivi"
ECHEANCE = (aujourdhui_paris() + timedelta(days=30)).isoformat()


@pytest.fixture
def foyer(session: SessionSql):
    """Un foyer de deux personnes du CRM, chacune avec son adresse."""
    personne = make_personne(session, prenom="Hélène", nom="Charpentier")
    personne.email = "helene.charpentier@exemple.fr"
    conjoint = make_personne(session, prenom="Marc", nom="Charpentier")
    conjoint.email = "marc.charpentier@exemple.fr"
    make_foyer(session, personne, conjoint)
    session.commit()
    return personne, conjoint


def _envoyer(client: TestClient, foyer) -> tuple[str, str, str]:
    """DER (signé par les deux) et contrôle LCB-FT (par la personne seule),
    dans une enveloppe."""
    personne, conjoint = foyer
    der = _document(client, personne.id, "der")
    lcb = _document(client, personne.id, "rapport_lcb_ft")
    r = client.post(
        f"/api/v1/personnes/{personne.id}/enveloppes-signature",
        json={
            "nom": "Conformité client - Hélène CHARPENTIER",
            "expire_le": ECHEANCE,
            "signataires": [
                {"personne_id": str(personne.id), "nom": "Hélène CHARPENTIER",
                 "email": "helene.charpentier@exemple.fr"},
                {"personne_id": str(conjoint.id), "nom": "Marc CHARPENTIER",
                 "email": "marc.charpentier@exemple.fr"},
            ],
            "documents": [
                {"document_id": der, "signataires": [str(personne.id), str(conjoint.id)]},
                {"document_id": lcb, "signataires": [str(personne.id)]},
            ],
        },
    )
    assert r.status_code == 201, r.text
    return der, lcb, r.json()["id"]


def _vieillir(session: SessionSql, enveloppe_id: str, jours: int) -> None:
    session.execute(
        sa.update(EnveloppeSignature)
        .where(EnveloppeSignature.id == uuid.UUID(enveloppe_id))
        .values(envoyee_le=datetime.now(timezone.utc) - timedelta(days=jours))
    )
    session.flush()


def _par_document(client: TestClient, **params) -> dict[str, dict]:
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    return {e["document_id"]: e for e in r.json()["elements"]}


def test_en_cours_document_client_et_son_enveloppe(
    client: TestClient, foyer, stockage_muet, prestataire,
) -> None:
    personne, _ = foyer
    der, lcb, enveloppe_id = _envoyer(client, foyer)
    lignes = _par_document(client)
    ligne = lignes[der]
    assert "famille" not in ligne
    assert ligne["type"] == "der"
    assert ligne["libelle"] == "Document d'entrée en relation (DER)"
    assert lignes[lcb]["libelle"] == "Contrôle LCB-FT client"
    assert ligne["personne"]["id"] == str(personne.id)
    assert ligne["personne"]["nature"] == "physique"
    assert ligne["enveloppe_id"] == enveloppe_id
    assert ligne["envoyee_le"] is not None
    assert ligne["signe_le"] is None
    assert ligne["date_limite"] == ECHEANCE
    assert ligne["en_retard"] is False
    # Le conseiller signe en premier, puis la personne et son conjoint.
    assert (ligne["nb_signataires"], ligne["nb_signes"]) == (3, 0)
    assert ligne["jours_sans_reponse"] == 0
    assert ligne["a_relancer"] is False


def test_relancer_propose_apres_5_jours_puis_remis_a_zero_par_une_relance(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire,
) -> None:
    personne, _ = foyer
    der, _, enveloppe_id = _envoyer(client, foyer)
    _vieillir(session, enveloppe_id, 4)
    assert _par_document(client)[der]["a_relancer"] is False
    _vieillir(session, enveloppe_id, 6)
    reponse = client.get(URL)
    ligne = {e["document_id"]: e for e in reponse.json()["elements"]}[der]
    assert (ligne["jours_sans_reponse"], ligne["a_relancer"]) == (6, True)
    assert reponse.json()["nb_a_relancer"] == 2

    # Une relance partie il y a 2 jours : le compteur repart de là.
    relance = datetime.now(timezone.utc) - timedelta(days=2)
    session.add(EmailProgramme(
        personne_id=personne.id, type="relance_signature",
        destinataire="helene.charpentier@exemple.fr", sujet="Relance",
        corps="Signature attendue.", envoyer_le=relance, envoye_le=relance, statut="envoye",
    ))
    session.flush()
    ligne = _par_document(client)[der]
    assert ligne["derniere_relance_le"] is not None
    assert (ligne["jours_sans_reponse"], ligne["a_relancer"]) == (2, False)


def test_la_relance_de_la_ligne_part_et_remet_le_compteur_a_zero(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire,
    boite_connectee, envoyeur,
) -> None:
    """Le bouton « Relancer » appelle la relance de l'enveloppe servie par la
    ligne : un mail part, il est tracé, et la ligne n'est plus à relancer."""
    der, _, enveloppe_id = _envoyer(client, foyer)
    _vieillir(session, enveloppe_id, 7)
    ligne = _par_document(client)[der]
    assert ligne["a_relancer"] is True

    r = client.post(f"/api/v1/enveloppes-signature/{ligne['enveloppe_id']}/relancer")
    assert r.status_code == 201, r.text
    assert len(envoyeur.appels) == 1
    assert r.json()["destinataire"] == envoyeur.appels[0][1]

    ligne = _par_document(client)[der]
    assert ligne["derniere_relance_le"] is not None
    assert (ligne["jours_sans_reponse"], ligne["a_relancer"]) == (0, False)


def test_signees_recentes_sans_enveloppe_ni_relance(
    client: TestClient, foyer, stockage_muet, prestataire,
) -> None:
    der, _, enveloppe_id = _envoyer(client, foyer)
    assert der not in _par_document(client, vue="signees")
    jour = aujourdhui_paris().isoformat()
    r = client.post(
        f"/api/v1/enveloppes-signature/{enveloppe_id}/confirmer", json={"date_signature": jour}
    )
    assert r.status_code == 200, r.text
    assert der not in _par_document(client)
    signee = _par_document(client, vue="signees")[der]
    assert signee["signe_le"] == jour
    assert signee["enveloppe_id"] is None
    assert signee["a_relancer"] is False and signee["jours_sans_reponse"] is None


def test_vue_inconnue_400(client: TestClient) -> None:
    assert client.get(URL, params={"vue": "tout"}).status_code == 400


def test_hors_perimetre_absent(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire,
) -> None:
    personne, _ = foyer
    der, _, _ = _envoyer(client, foyer)
    assert der in _par_document(client)
    personne.cabinet_id = make_cabinet(session).id
    session.flush()
    assert der not in _par_document(client)


def test_filtres_d_equipe(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire,
) -> None:
    """La barre Responsable / Cabinet / Conseiller des autres listes : un
    autre conseiller filtre la ligne, un cabinet hors périmètre répond 404."""
    personne, _ = foyer
    der, _, _ = _envoyer(client, foyer)
    assert der in _par_document(client, conseiller_id=str(personne.conseiller_id))
    assert der in _par_document(client, cabinet_id=str(personne.cabinet_id))
    autre = make_utilisateur(session)
    assert der not in _par_document(client, conseiller_id=str(autre.id))
    etranger = make_cabinet(session)
    assert client.get(URL, params={"cabinet_id": str(etranger.id)}).status_code == 404


def test_pas_de_relance_sans_signataire_joignable(
    client: TestClient, session: SessionSql, foyer, stockage_muet, prestataire,
) -> None:
    """La relance répond 409 sans signataire en attente avec une adresse :
    pas de bouton qui finirait en refus."""
    der, _, enveloppe_id = _envoyer(client, foyer)
    _vieillir(session, enveloppe_id, 9)
    session.execute(
        sa.update(SignataireDocument)
        .where(SignataireDocument.document_genere_id == uuid.UUID(der))
        .values(email=None)
    )
    session.flush()
    ligne = _par_document(client)[der]
    assert (ligne["jours_sans_reponse"], ligne["a_relancer"]) == (9, False)
