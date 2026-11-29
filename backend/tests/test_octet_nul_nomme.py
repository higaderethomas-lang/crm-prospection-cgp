"""L'octet nul est refusé AU SCHÉMA, et l'erreur nomme le champ.

Le seul filet de `app/main.py` ne suffit pas : Postgres refuse le
caractère, l'erreur ne porte pas le nom du champ, et le 422 dit « le corps
contient un caractère... » sans dire où. Les alias partagés
(`Nom500`, `Texte200`, les `TexteNonVide` de chaque périmètre)
portent donc `SansOctetNul` (`app/schemas/texte.py`) : c'est pydantic
qui répond, avec le chemin du champ. Le filet reste pour les textes qui
voyagent dans une structure JSON libre.
"""

import uuid

from fastapi.testclient import TestClient



# --- reglages et reglementaire ----


def test_octet_nul_dans_la_signature_de_mail_422_champ_nomme(
    client: TestClient,
) -> None:
    reponse = client.put(
        "/api/v1/reglages/mails-rdv/signature",
        json={"signature": "Cordialement\x00"},
    )
    assert reponse.status_code == 422
    assert "signature" in str(
        reponse.json()["erreur"].get("details", "")
    ), reponse.text


def test_octet_nul_dans_les_mentions_legales_422_champ_nomme(
    client: TestClient,
) -> None:
    """`mentions_legales` est un `TexteLong` : le champ type du
    copier-coller depuis un document."""
    reponse = client.put(
        "/api/v1/reglages/mails-rdv/signature-structuree",
        json={"nom": "Jean Conseil", "mentions_legales": "RCS Paris\x00"},
    )
    assert reponse.status_code == 422
    assert "mentions_legales" in str(
        reponse.json()["erreur"].get("details", "")
    ), reponse.text


def test_octet_nul_dans_le_contenu_d_un_document_422_champ_nomme(
    client: TestClient,
) -> None:
    """Le corps se valide AVANT la recherche du document : un identifiant
    quelconque suffit à prouver l'alias de `reglementaire.py`."""
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{uuid.uuid4()}",
        json={"contenu_html": "<p>Article\x001</p>"},
    )
    assert reponse.status_code == 422
    assert "contenu_html" in str(
        reponse.json()["erreur"].get("details", "")
    ), reponse.text
