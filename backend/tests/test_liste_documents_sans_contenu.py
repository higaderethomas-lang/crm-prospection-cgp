"""La liste des documents d'une fiche ne transporte pas leur HTML.

Mesuré : 577 460 octets pour un seul DER, 1 161 427 pour DER et bilan, à
chaque ouverture de la Conformité client (les polices Inter en base64 de
chaque document composé). Le contenu se lit document par document.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_lead


def test_la_liste_sans_contenu_le_document_avec(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "lettre_mission"},
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>Contenu lourd.</p>"},
    )

    liste = client.get(f"/api/v1/personnes/{personne.id}/documents-reglementaires")
    assert liste.status_code == 200
    (element,) = liste.json()["elements"]
    assert element["contenu_html"] is None

    seul = client.get(f"/api/v1/documents-reglementaires/{cree['id']}")
    assert seul.json()["contenu_html"] == "<p>Contenu lourd.</p>"
