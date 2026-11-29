"""Brique OAuth Google : elle ne parle qu'à Google, elle ne touche pas la base.

Aucun appel réseau réel : `httpx.post` et `httpx.get` du module sont
monkeypatchés. Chaque test vérifie CE QUI EST
ENVOYÉ à Google autant que ce qui en est lu : les paramètres de l'URL
d'autorisation sont la partie qu'aucun test d'intégration ne rattrapera.
"""

import base64
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.services import gmail_auth


def _reponse(donnees: dict, statut: int = 200) -> httpx.Response:
    return httpx.Response(
        statut, json=donnees, request=httpx.Request("POST", "https://exemple.test")
    )


def test_url_autorisation_porte_offline_et_consent():
    """`access_type=offline` et `prompt=consent` ne sont pas décoratifs : sans
    le premier Google ne délivre jamais de refresh token, sans le second une
    RÉ-autorisation du même compte n'en délivre pas non plus. Les deux
    échouent en silence, avec un access token d'une heure qui donne l'illusion
    que la connexion a marché."""
    url = gmail_auth.construire_url_autorisation("id-client", "https://retour", "abc", "defi")
    parametres = parse_qs(urlparse(url).query)
    assert parametres["access_type"] == ["offline"]
    assert parametres["prompt"] == ["consent"]
    assert parametres["state"] == ["abc"]
    # PKCE S256 : sans lui, un code intercepté
    # s'échange avec le seul secret client.
    assert parametres["code_challenge"] == ["defi"]
    assert parametres["code_challenge_method"] == ["S256"]
    assert parametres["redirect_uri"] == ["https://retour"]
    assert parametres["response_type"] == ["code"]


def test_url_autorisation_ne_demande_que_gmail_send():
    """Toute lecture de boîte est un scope RESTREINT chez Google : audit de
    sécurité externe payé et annuel. Ce test est le garde-fou du coût."""
    url = gmail_auth.construire_url_autorisation("id-client", "https://retour", "abc", "defi")
    scopes = parse_qs(urlparse(url).query)["scope"][0].split()
    assert "https://www.googleapis.com/auth/gmail.send" in scopes
    assert not any("readonly" in s or "modify" in s for s in scopes)
    # Aucun scope Gmail au-delà de l'envoi : la classe de coût du projet
    # tient à cette ligne.
    assert [s for s in scopes if "gmail" in s] == [
        "https://www.googleapis.com/auth/gmail.send"
    ]


def test_url_autorisation_demande_l_agenda():
    """Créer l'invitation de rendez-vous et son Meet. Scope sensible
    chez Google, comme `gmail.send`, et non restreint : revue Google, pas
    d'audit externe payant. Les événements seulement, jamais les
    calendriers entiers."""
    url = gmail_auth.construire_url_autorisation("id-client", "https://retour", "abc", "defi")
    scopes = parse_qs(urlparse(url).query)["scope"][0].split()
    assert "https://www.googleapis.com/auth/calendar.events" in scopes
    assert "https://www.googleapis.com/auth/calendar" not in scopes


def test_echanger_code_rend_les_jetons(monkeypatch):
    capture = {}

    def faux_post(url, **kwargs):
        capture["url"] = url
        capture["data"] = kwargs.get("data")
        return _reponse({"access_token": "at", "refresh_token": "rt"})

    monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)
    jetons = gmail_auth.echanger_code("id", "secret", "le-code", "https://retour", "verificateur")
    assert jetons["refresh_token"] == "rt"
    assert capture["url"] == gmail_auth.URL_JETON
    assert capture["data"]["grant_type"] == "authorization_code"
    assert capture["data"]["code"] == "le-code"
    assert capture["data"]["client_id"] == "id"
    assert capture["data"]["client_secret"] == "secret"
    # La redirect_uri est renvoyée à l'échange, et Google la compare caractère
    # par caractère à celle qu'il a vue à l'autorisation.
    assert capture["data"]["redirect_uri"] == "https://retour"
    assert capture["data"]["code_verifier"] == "verificateur"


def test_echanger_code_sans_refresh_token_leve(monkeypatch):
    """Cas courant d'une boîte déjà connectée. Sans refresh token la connexion
    expirerait dans l'heure : mieux vaut un échec franc qu'une connexion qui
    meurt en silence le lendemain."""
    monkeypatch.setattr(
        gmail_auth.httpx, "post", lambda url, **k: _reponse({"access_token": "at"})
    )
    with pytest.raises(gmail_auth.ErreurGoogle):
        gmail_auth.echanger_code("id", "secret", "le-code", "https://retour", "verificateur")


def test_echanger_code_refuse_par_google_leve(monkeypatch):
    monkeypatch.setattr(
        gmail_auth.httpx,
        "post",
        lambda url, **k: _reponse(
            {"error": "invalid_grant", "error_description": "code expiré"}, 400
        ),
    )
    with pytest.raises(gmail_auth.ErreurGoogle):
        gmail_auth.echanger_code("id", "secret", "le-code", "https://retour", "verificateur")


def test_reponse_non_json_leve(monkeypatch):
    """Page d'erreur HTML sur un 502 : ValueError du parseur, pas une trace
    brute qui remonte au navigateur."""

    def faux_post(url, **kwargs):
        return httpx.Response(
            502, text="<html>Bad Gateway</html>",
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)
    with pytest.raises(gmail_auth.ErreurGoogle):
        gmail_auth.echanger_code("id", "secret", "le-code", "https://retour", "verificateur")


def test_rafraichir_jeton_rend_un_access_token(monkeypatch):
    capture = {}

    def faux_post(url, **kwargs):
        capture["data"] = kwargs.get("data")
        return _reponse({"access_token": "at-frais", "expires_in": 3599})

    monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)
    jetons = gmail_auth.rafraichir_jeton("id", "secret", "rt")
    assert jetons["access_token"] == "at-frais"
    assert capture["data"]["grant_type"] == "refresh_token"
    # Contrairement à Microsoft, Google ne fait pas tourner le refresh token :
    # la réponse n'en contient pas, celui d'origine reste valable.
    assert "refresh_token" not in jetons


def test_adresse_du_compte(monkeypatch):
    monkeypatch.setattr(
        gmail_auth.httpx,
        "get",
        lambda url, **k: httpx.Response(
            200, json={"email": "cgp@exemple.fr", "email_verified": True},
            request=httpx.Request("GET", url),
        ),
    )
    assert gmail_auth.adresse_du_compte("at") == "cgp@exemple.fr"


@pytest.mark.parametrize("verifie", [{"email_verified": False}, {}])
def test_adresse_non_verifiee_rend_une_chaine_vide(monkeypatch, verifie):
    """L'adresse décide à quel compte la boîte est attribuée (C2) : une
    adresse que Google ne certifie pas ne vaut rien."""
    monkeypatch.setattr(
        gmail_auth.httpx,
        "get",
        lambda url, **k: httpx.Response(
            200, json={"email": "cgp@exemple.fr", **verifie},
            request=httpx.Request("GET", url),
        ),
    )
    assert gmail_auth.adresse_du_compte("at") == ""


def test_adresse_du_compte_en_echec_rend_une_chaine_vide(monkeypatch):
    """Un échec rend "", que le callback refuse : aucun jeton rangé sans
    adresse attribuable (C2)."""

    def faux_get(url, **kwargs):
        raise httpx.ConnectError("réseau")

    monkeypatch.setattr(gmail_auth.httpx, "get", faux_get)
    assert gmail_auth.adresse_du_compte("at") == ""


def test_envoyer_message_poste_un_rfc822_encode(monkeypatch):
    capture = {}

    def faux_post(url, **kwargs):
        capture["url"] = url
        capture["json"] = kwargs.get("json")
        capture["headers"] = kwargs.get("headers")
        return _reponse({"id": "18f"})

    monkeypatch.setattr(gmail_auth.httpx, "post", faux_post)
    gmail_auth.envoyer_message("at", "client@exemple.fr", "Objet", "Bonjour,\nÀ demain.")

    assert capture["url"].endswith("/gmail/v1/users/me/messages/send")
    assert capture["headers"]["Authorization"] == "Bearer at"
    brut = base64.urlsafe_b64decode(capture["json"]["raw"]).decode("utf-8")
    assert "To: client@exemple.fr" in brut
    # Sujet accentué : encodé RFC 2047, donc jamais en clair dans l'en-tête.
    assert "Subject:" in brut
    assert "À demain." in brut
    # Aucun From : Gmail pose l'adresse du compte authentifié. En poser un qui
    # ne serait pas exactement cette adresse ferait refuser le message.
    assert "From:" not in brut


def test_envoyer_message_en_echec_leve(monkeypatch):
    monkeypatch.setattr(
        gmail_auth.httpx,
        "post",
        lambda url, **k: _reponse({"error": {"message": "quota"}}, 429),
    )
    with pytest.raises(gmail_auth.ErreurGoogle):
        gmail_auth.envoyer_message("at", "client@exemple.fr", "Objet", "Corps")


def test_defi_pkce_suit_la_rfc_7636():
    """Vecteur de l'annexe B de RFC 7636."""
    assert (
        gmail_auth.defi_pkce("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )
