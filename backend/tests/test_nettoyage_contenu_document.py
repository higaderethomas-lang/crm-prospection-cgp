"""Le HTML saisi à l'édition d'un brouillon est nettoyé avant stockage."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_lead


def test_une_iframe_interne_ne_se_stocke_pas(client: TestClient, session: SessionSql):
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={
            "contenu_html": '<p>Texte.</p><iframe src="http://api:8000/health">'
            "</iframe><script>fetch('http://10.0.0.1/')</script>"
        },
    )
    assert reponse.status_code == 200
    assert reponse.json()["contenu_html"] == "<p>Texte.</p>"


def test_un_script_seul_est_refuse_plutot_que_stocke_vide(
    client: TestClient, session: SessionSql
):
    """`<script>` seul nettoyé donnerait une chaîne
    vide, stockée en 200 sans le dire au CGP. Refusé en 422."""
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<script>alert(1)</script>"},
    )
    assert reponse.status_code == 422


def test_un_script_a_cote_d_un_contenu_reel_ne_le_vide_pas(
    client: TestClient, session: SessionSql
):
    """Le nettoyage retire le `<script>` mais garde
    le contenu réel qui l'entoure, sans déclencher le refus du vide."""
    personne = make_lead(session)
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    ).json()
    reponse = client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}",
        json={"contenu_html": "<p>ok</p><script>x</script>"},
    )
    assert reponse.status_code == 200
    assert reponse.json()["contenu_html"] == "<p>ok</p>"
