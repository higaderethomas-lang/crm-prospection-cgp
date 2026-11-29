"""La porte de l'IA : sans clé, Mistral est indisponible ; avec une clé, le
client passe par un `httpx.MockTransport` (jamais le réseau), journalise
l'appel et ne relit pas deux fois le même document."""

import httpx
import pytest

from app.config import reglages
from app.services import mistral_ocr
from app.services.ia import plafond


def test_sans_cle_ia_indisponible() -> None:
    assert reglages.mistral_api_key is None
    assert mistral_ocr.configure() is False


@pytest.fixture
def cle_factice(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")


def test_ocr_par_transport_simule_journalise_et_memorise(
    cle_factice, journal_ia_hors_base
) -> None:
    appels: list[str] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        appels.append(requete.url.path)
        assert requete.headers["Authorization"] == "Bearer cle-de-test"
        return httpx.Response(200, json={"pages": [{"markdown": "Attestation RC pro"}]})

    assert mistral_ocr.configure() is True
    client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(repondre))
    with plafond.geste_humain():
        assert client.ocr(b"%PDF-1.4 factice", "application/pdf") == "Attestation RC pro"
        # Le même document relu sort de la mémoire, sans nouvel appel.
        assert client.ocr(b"%PDF-1.4 factice", "application/pdf") == "Attestation RC pro"
    assert appels == ["/v1/ocr"]
    assert len(journal_ia_hors_base) == 1


def test_plafond_atteint_bloque_hors_geste(cle_factice, monkeypatch) -> None:
    from app.services.ia import journal

    monkeypatch.setattr(journal, "cout_du_jour", lambda *_: 1_000.0)

    def interdit(requete: httpx.Request) -> httpx.Response:
        raise AssertionError("aucune requête ne doit partir au-delà du plafond")

    client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(interdit))
    with pytest.raises(mistral_ocr.ErreurMistral, match="plafond du jour"):
        client.ocr(b"%PDF-1.4 autre", "application/pdf")
