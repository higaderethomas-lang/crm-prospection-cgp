"""Annuler un envoi en signature. Le document redevient finalisé, plus rien
n'est en attente, et il peut repartir."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_lead
from tests.test_reglementaire import _document_finalise


def test_l_envoi_s_annule_et_le_document_repart(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    document = _document_finalise(client, personne.id, monkeypatch)
    envoye = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer",
        json={"date_limite": "2030-01-01", "signataires": [{"nom": "Pascal Lambert", "email": "p@lambert.test"}]},
    )
    assert envoye.status_code == 200, envoye.text
    # Le conseiller devant, puis le signataire désigné (enveloppe).
    assert envoye.json()["nb_signataires"] == 2

    annule = client.post(f"/api/v1/documents-reglementaires/{document['id']}/signature/annuler")
    assert annule.status_code == 200, annule.text
    corps = annule.json()
    assert corps["statut"] == "finalise"
    assert corps["signataires"] == []
    assert corps["date_limite_signature"] is None

    # Il repart, avec de nouveaux signataires.
    renvoye = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer",
        json={"signataires": [{"nom": "Bruno Guillot", "email": "b@guillot.test"}]},
    )
    assert renvoye.status_code == 200, renvoye.text
    # Le conseiller devant (enveloppe), puis le nouveau signataire.
    assert [s["nom"] for s in renvoye.json()["signataires"]][1:] == ["Bruno Guillot"]
    assert renvoye.json()["signataires"][0]["personne_id"] is None


def test_seul_un_envoi_en_cours_s_annule(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    personne = make_lead(session)
    document = _document_finalise(client, personne.id, monkeypatch)
    r = client.post(f"/api/v1/documents-reglementaires/{document['id']}/signature/annuler")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "statut_invalide"
