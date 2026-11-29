"""Le PDF d'un contrôle LCB-FT client figé (`GET /questionnaires/{id}/pdf`).

Seul questionnaire gardé dans ce périmètre : le contrôle LCB-FT client, un
`questionnaire_envoi` de famille `client`. Le rendu Chromium est remplacé par
un octet de PDF : ce qui est vérifié ici, c'est la route (périmètre, figé,
modèle) et le HTML composé, pas le moteur d'impression.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import QuestionnaireEnvoi
from app.services import questionnaires_pdf
from tests.factories import make_personne
from tests.test_lcbft_magasin import REPONSES, _poser

pytestmark = pytest.mark.usefixtures("registre_vierge")


@pytest.fixture
def html_rendu(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    rendus: list[str] = []

    def _rendre(html: str) -> bytes:
        rendus.append(html)
        return b"%PDF-1.7 controle"

    monkeypatch.setattr("app.routers.lcbft.rendre_pdf", _rendre)
    return rendus


def test_le_controle_fige_se_telecharge(
    client: TestClient, session: SessionSql, html_rendu: list[str]
) -> None:
    personne = make_personne(session, nom="Lenoir", prenom="Pascal")
    pose = _poser(client, personne.id)
    assert pose.status_code == 201 or pose.status_code == 200, pose.text
    reponse = client.get(f"/api/v1/questionnaires/{pose.json()['id']}/pdf")
    assert reponse.status_code == 200, reponse.text
    assert reponse.headers["content-type"] == "application/pdf"
    assert reponse.content.startswith(b"%PDF")
    assert "controle-lcb-ft-client" in reponse.headers["content-disposition"]
    html = html_rendu[0]
    assert "Contrôle LCB-FT client" in html
    assert "Niveau de vigilance" in html
    assert "Pascal" in html


def test_un_envoi_inconnu_rend_404(client: TestClient, html_rendu: list[str]) -> None:
    reponse = client.get(f"/api/v1/questionnaires/{uuid.uuid4()}/pdf")
    assert reponse.status_code == 404
    assert html_rendu == []


def test_un_controle_pas_encore_fige_rend_404(
    client: TestClient, session: SessionSql, html_rendu: list[str]
) -> None:
    personne = make_personne(session, nom="Renard", prenom="Guillaume")
    envoi = QuestionnaireEnvoi(personne_id=personne.id, famille="client", modele="lcbft_client")
    session.add(envoi)
    session.flush()
    reponse = client.get(f"/api/v1/questionnaires/{envoi.id}/pdf")
    assert reponse.status_code == 404
    assert html_rendu == []


def test_un_autre_modele_rend_404(
    client: TestClient, session: SessionSql, html_rendu: list[str]
) -> None:
    """Les questionnaires investisseur sont hors périmètre : leur ligne, s'il
    en reste en base, ne s'imprime pas par cette route."""
    personne = make_personne(session, nom="Sicard", prenom="Martine")
    pose = _poser(client, personne.id)
    envoi = session.get(QuestionnaireEnvoi, uuid.UUID(pose.json()["id"]))
    envoi.modele = "connaissance"
    session.flush()
    reponse = client.get(f"/api/v1/questionnaires/{envoi.id}/pdf")
    assert reponse.status_code == 404
    assert html_rendu == []


def test_le_niveau_retenu_fait_foi_et_le_calcul_se_dit() -> None:
    engagement = questionnaires_pdf.Engagement(
        niveau_retenu="renforcee",
        retenu_motif="Montage patrimonial à documenter",
        engage_par="Pascal LENOIR",
        engage_le="20 octobre 2026",
    )
    lignes = dict(questionnaires_pdf.conclusion({"niveau": "normale", "couperets": []}, engagement))
    assert lignes["Niveau de vigilance"] == "Vigilance renforcée"
    assert lignes["Niveau calculé par l'outil"] == "Vigilance normale"
    assert lignes["Motif du niveau retenu"] == "Montage patrimonial à documenter"
    assert lignes["Engagement"] == "Engagé par Pascal LENOIR le 20 octobre 2026"


def test_les_reponses_se_lisent_en_toutes_lettres() -> None:
    lignes = dict(questionnaires_pdf.lignes_lisibles(REPONSES))
    assert lignes["Personne politiquement exposée"] == "Non"
    assert lignes["Pièce d'identité en cours de validité vérifiée"] == "Oui"
