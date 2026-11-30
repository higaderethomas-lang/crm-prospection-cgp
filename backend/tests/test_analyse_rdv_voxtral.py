"""Transcription Voxtral et extraction de conversation du client Mistral.
Transport httpx mocké : zéro réseau."""

import httpx
import pytest

from app.config import reglages
from app.services import mistral_ocr


@pytest.fixture
def mistral_configure(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")
    monkeypatch.setattr(reglages, "mistral_intervalle_min_requetes_s", 0.0)


class TestTranscrire:
    def test_post_multipart_et_texte_rendu(self, mistral_configure):
        vus = {}

        def repondre(requete: httpx.Request) -> httpx.Response:
            vus["chemin"] = requete.url.path
            vus["contenu"] = requete.headers.get("content-type", "")
            vus["corps"] = requete.read()
            return httpx.Response(200, json={"text": "  Bonjour, asseyez-vous.  "})

        client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(repondre))
        texte = client.transcrire(b"ID3\x04audio", "audio/mpeg", "rdv.mp3")
        assert texte == "Bonjour, asseyez-vous."
        assert vus["chemin"] == "/v1/audio/transcriptions"
        assert vus["contenu"].startswith("multipart/form-data")
        # Le modèle imposé : voxtral-mini (Voxtral Small ne répond pas sur
        # cet endpoint : ne pas re-tenter).
        assert mistral_ocr.MODELE_TRANSCRIPTION.encode() in vus["corps"]
        assert mistral_ocr.MODELE_TRANSCRIPTION.startswith("voxtral-mini-")
        assert b"rdv.mp3" in vus["corps"]

    def test_refus_porte_son_statut(self, mistral_configure):
        # Le routeur audio a besoin du 400 de Voxtral (enregistrement
        # illisible, 422 côté client) : le statut voyage sur l'exception.
        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(lambda r: httpx.Response(400))
        )
        with pytest.raises(mistral_ocr.ErreurMistral) as exc:
            client.transcrire(b"a", "audio/mpeg")
        assert exc.value.statut == 400

    def test_texte_absent_rend_chaine_vide(self, mistral_configure):
        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))
        )
        assert client.transcrire(b"a", "audio/mpeg") == ""


class TestExtraireConversation:
    def test_json_object_et_schema_dans_le_prompt(self, mistral_configure):
        vus = {}

        def repondre(requete: httpx.Request) -> httpx.Response:
            import json

            vus["payload"] = json.loads(requete.read())
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": '{"ville": {"valeur": "Annecy"}}'}}
                    ]
                },
            )

        client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(repondre))
        brut = client.extraire_conversation("transcript du RDV", "prompt système")
        assert brut == {"ville": {"valeur": "Annecy"}}
        payload = vus["payload"]
        # `json_object` + schéma dans le prompt, jamais le json_schema
        # strict (il corrompt les clés).
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["messages"][0] == {
            "role": "system",
            "content": "prompt système",
        }

    def test_reponse_illisible_est_une_panne(self, mistral_configure):
        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, json={"choices": [{"message": {"content": "pas du JSON"}}]}
                )
            )
        )
        with pytest.raises(mistral_ocr.ErreurMistral):
            client.extraire_conversation("t", "s")


def _reponse_chat(contenu: str, finish_reason: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": contenu}, "finish_reason": finish_reason}]},
    )


class TestGardesDeLecture:
    """Seconde demande, erreur du modèle et mémoire de la porte."""

    def test_json_illisible_redemande_une_fois_avec_le_motif(self, mistral_configure):
        import json

        vus: list = []
        reponses = [_reponse_chat('{"ville": '), _reponse_chat('{"ville": "Annecy"}')]

        def repondre(requete: httpx.Request) -> httpx.Response:
            vus.append(json.loads(requete.read()))
            return reponses.pop(0)

        client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(repondre))
        assert client.extraire_conversation("t", "s") == {"ville": "Annecy"}
        assert len(vus) == 2
        assert vus[1]["messages"][-2] == {"role": "assistant", "content": '{"ville": '}
        assert "pas un JSON valide" in vus[1]["messages"][-1]["content"]
        assert "max_tokens" not in vus[1]

    def test_sortie_coupee_redemandee_plafond_releve(self, mistral_configure):
        import json

        vus: list = []
        reponses = [
            _reponse_chat('{"ville": "Annecy"}', "length"),
            _reponse_chat('{"ville": "Annecy", "codePostal": "74000"}'),
        ]

        def repondre(requete: httpx.Request) -> httpx.Response:
            vus.append(json.loads(requete.read()))
            return reponses.pop(0)

        client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(repondre))
        assert client.extraire_conversation("t", "s")["codePostal"] == "74000"
        assert vus[1]["max_tokens"] == 24000

    def test_encore_illisible_est_une_sortie_illisible(self, mistral_configure):
        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(lambda r: _reponse_chat("pas du JSON"))
        )
        with pytest.raises(mistral_ocr.SortieIllisible) as exc:
            client.extraire_conversation("t", "s")
        assert isinstance(exc.value, ValueError)

    @pytest.mark.parametrize(
        "corps",
        [
            {"choices": []},
            {"choices": [{"message": {"content": ""}, "finish_reason": "error"}]},
        ],
    )
    def test_erreur_du_modele_rejouee_comme_une_panne(
        self, mistral_configure, monkeypatch, corps
    ):
        monkeypatch.setattr(mistral_ocr.time, "sleep", lambda s: None)
        reponses = [httpx.Response(200, json=corps), _reponse_chat('{"a": 1}')]
        client = mistral_ocr.ClientMistral(
            transport=httpx.MockTransport(lambda r: reponses.pop(0))
        )
        assert client.extraire_conversation("t", "s") == {"a": 1}

    def test_redepot_ne_repaie_ni_transcription_ni_extraction(self, mistral_configure):
        vus: list = []

        def repondre(requete: httpx.Request) -> httpx.Response:
            vus.append(requete.url.path)
            if requete.url.path == "/v1/audio/transcriptions":
                return httpx.Response(200, json={"text": "Bonjour."})
            return _reponse_chat('{"ville": "Annecy"}')

        for _ in range(2):
            client = mistral_ocr.ClientMistral(transport=httpx.MockTransport(repondre))
            assert client.transcrire(b"ID3audio", "audio/mpeg") == "Bonjour."
            assert client.extraire_conversation("t", "s", garder=True) == {"ville": "Annecy"}
        assert vus == ["/v1/audio/transcriptions", "/v1/chat/completions"]
        # Une rédaction (sans `garder`) se redemande toujours.
        client.extraire_conversation("t", "s")
        assert len(vus) == 3
