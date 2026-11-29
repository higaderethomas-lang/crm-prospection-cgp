"""L'exemplaire signé d'une signature hors outil se rattache au document.

Sans Yousign, « Signé » servirait le PDF de finalisation, identique octet
pour octet à celui d'avant l'envoi, et le scan signé n'aurait d'autre place
que le Drive, sans lien avec le document. La version signée fait foi dès
qu'elle existe : déposée sur la ligne, c'est elle que `GET .../pdf` sert.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import DocumentGenere
from tests.socle import ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.factories import make_lead
from tests.test_depot_pdf_actif import PDF_LANCEMENT_ECHAPPE, PDF_PAGES, PDF_SAIN, _pdf

SCAN = PDF_SAIN
AUTRE_SCAN = _pdf("<< /Type /Catalog /Pages 2 0 R /Lang (fr) >>", *PDF_PAGES)


@pytest.fixture
def coffre(monkeypatch) -> dict:
    """Le coffre en mémoire : finalisation et exemplaire signé, chacun sa clé."""
    finalises: dict[uuid.UUID, bytes] = {}
    signes: dict[uuid.UUID, bytes] = {}
    module = "app.services.stockage_documents"
    monkeypatch.setattr(f"{module}.enregistrer_pdf", finalises.__setitem__)
    monkeypatch.setattr(f"{module}.lire_pdf", finalises.get)
    monkeypatch.setattr(f"{module}.enregistrer_pdf_signe", signes.__setitem__)
    monkeypatch.setattr(f"{module}.lire_pdf_signe", signes.get)
    return signes


def _document(client: TestClient, session: SessionSql, signer: bool = True) -> str:
    personne = make_lead(session)
    session.commit()
    document_id = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()["id"]
    client.patch(
        f"/api/v1/documents-reglementaires/{document_id}",
        json={"contenu_html": "<p>DER.</p>"},
    )
    assert client.post(
        f"/api/v1/documents-reglementaires/{document_id}/finaliser"
    ).status_code == 200
    if signer:
        client.post(f"/api/v1/documents-reglementaires/{document_id}/signature/envoyer")
        r = client.post(
            f"/api/v1/documents-reglementaires/{document_id}/signature/confirmer",
            json={"date_signature": aujourdhui_paris().isoformat()},
        )
        assert r.status_code == 200, r.text
    return document_id


def _deposer(client: TestClient, document_id: str, contenu: bytes = SCAN, nom="scan.pdf"):
    return client.post(
        f"/api/v1/documents-reglementaires/{document_id}/exemplaire-signe",
        files={"fichier": (nom, contenu, "application/pdf")},
    )


def test_l_exemplaire_depose_devient_le_pdf_servi(
    client: TestClient, session: SessionSql, coffre: dict
) -> None:
    document_id = _document(client, session)
    lu = client.get(f"/api/v1/documents-reglementaires/{document_id}").json()
    assert lu["depot_exemplaire_possible"] is True

    r = _deposer(client, document_id)

    assert r.status_code == 200, r.text
    assert r.json()["exemplaire_signe_depose_le"] is not None
    assert r.json()["depot_exemplaire_possible"] is False
    pdf = client.get(f"/api/v1/documents-reglementaires/{document_id}/pdf")
    assert pdf.content == SCAN
    assert "-signe.pdf" in pdf.headers["content-disposition"]
    session.expire_all()
    document = session.get(DocumentGenere, uuid.UUID(document_id))
    assert document.exemplaire_signe_depose_par == ID_UTILISATEUR_DEV


def test_un_exemplaire_ne_se_remplace_pas(
    client: TestClient, session: SessionSql, coffre: dict
) -> None:
    document_id = _document(client, session)
    assert _deposer(client, document_id).status_code == 200

    r = _deposer(client, document_id, AUTRE_SCAN)

    assert r.status_code == 409, r.text
    assert r.json()["erreur"]["code"] == "exemplaire_deja_depose"
    assert coffre[uuid.UUID(document_id)] == SCAN


def test_un_document_non_signe_ne_recoit_pas_d_exemplaire(
    client: TestClient, session: SessionSql, coffre: dict
) -> None:
    document_id = _document(client, session, signer=False)
    assert _deposer(client, document_id).status_code == 409
    assert coffre == {}


def test_seul_un_pdf_se_depose(
    client: TestClient, session: SessionSql, coffre: dict
) -> None:
    document_id = _document(client, session)
    r = client.post(
        f"/api/v1/documents-reglementaires/{document_id}/exemplaire-signe",
        files={"fichier": ("scan.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, "image/png")},
    )
    assert r.status_code == 422, r.text
    assert coffre == {}


def test_un_pdf_actif_se_refuse_comme_au_portail(
    client: TestClient, session: SessionSql, coffre: dict
) -> None:
    """L'exemplaire devient le PDF que le Drive sert au client : un
    lancement de programme s'ouvrirait chez lui (même verdict qu'au
    portail). Refusé, jamais aplati : l'aplatir détruirait la signature."""
    document_id = _document(client, session)
    r = _deposer(client, document_id, PDF_LANCEMENT_ECHAPPE)
    assert r.status_code == 422, r.text
    assert coffre == {}
