"""Un Yousign simulé (mode session) pour les tests : `httpx.MockTransport`.

La connexion est réduite à son squelette (l'amorce répond 200, puis `/me`) :
le parcours des écrans est testé une fois, dans
`test_yousign_session.py`. Chaque réponse est une FONCTION qui fabrique une
réponse neuve : un même objet `httpx.Response` ne se rejoue pas.

UN COMPTE QUI REFUSE PASSE PAR LES ÉCRANS : seul
un refus de l'écran mot de passe met le compte « à reconnecter », le faux
`connexion_ok=False` le joue donc pour de vrai (amorce, identifiant, mot de
passe refusé en 400). `connexions` compte les amorces : une panne ne doit
jamais rouvrir de session."""

import io
import json

import httpx
import pypdfium2

from app.services import signature_yousign
from app.services.yousign_session import SessionYoutrust


def mfa_factors(actif: str | None = None) -> dict:
    """La forme réelle de `mfaFactors` (`GET /me`, telle que l'API la renvoie) :
    un dict jamais vide, un facteur par type. Sans `actif`, les trois sont
    inactifs (pas de double authentification) ; avec `actif` (ex. `"otp"`),
    ce facteur est actif."""
    facteurs = {
        "otp": {"active": False, "enrolled": False, "default": False},
        "recovery_code": {"active": False, "enrolled": False, "default": False},
        "biometrics": {"active": False, "enrolled": False, "default": False},
    }
    if actif is not None:
        facteurs[actif] = {"active": True, "enrolled": True, "default": True}
    return facteurs


class FauxYousign:
    def __init__(self, *, reponses=None, me=None, connexion_ok: bool = True) -> None:
        self.appels: list[tuple[str, str]] = []
        self.corps: list[tuple[str, str, dict]] = []
        self.reponses = dict(reponses or {})
        self.me = me if me is not None else {"email": "titulaire@cabinet.test", "mfaFactors": mfa_factors()}
        self.connexion_ok = connexion_ok
        self.connexions = 0

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.path
        if chemin == "/authentication/login":
            self.connexions += 1
            if not self.connexion_ok:
                return httpx.Response(
                    302, headers={"location": "https://auth.yousign.app/u/login/identifier?state=s1"}
                )
            return httpx.Response(200, text="connecte")
        if requete.url.host == "auth.yousign.app":
            if chemin == "/u/login/identifier" and requete.method == "GET":
                return httpx.Response(200, text="<form></form>")
            if chemin == "/u/login/identifier":
                return httpx.Response(302, headers={"location": "/u/login/password?state=s2"})
            return httpx.Response(400, text="Wrong email or password")
        if not self.connexion_ok:
            return httpx.Response(401, json={"message": "Authentication Required"})
        if chemin != "/me":
            self.appels.append((requete.method, chemin))
        if requete.headers.get("content-type", "").startswith("application/json") and requete.content:
            self.corps.append((requete.method, chemin, json.loads(requete.content)))
        cle = f"{requete.method} {chemin}"
        if cle in self.reponses:
            return self.reponses[cle](requete)
        if cle == "GET /me":
            return httpx.Response(200, json=self.me)
        return httpx.Response(200, json={})

    def session(self, email: str = "titulaire@cabinet.test", mot_de_passe: str = "secret") -> SessionYoutrust:
        client = httpx.Client(transport=httpx.MockTransport(self), follow_redirects=False)
        return SessionYoutrust(email, mot_de_passe, client=client)

    def corps_de(self, methode: str, chemin: str) -> list[dict]:
        return [c for m, p, c in self.corps if m == methode and p == chemin]


def brancher(monkeypatch, faux: FauxYousign) -> FauxYousign:
    """Toute session ouverte par l'application parle à ce faux, et les
    attentes du transport (reprises 429, `/me`) ne dorment pas."""
    monkeypatch.setattr(signature_yousign, "ouvrir_session", lambda email, mot_de_passe: faux.session(email, mot_de_passe))
    monkeypatch.setattr("app.services.yousign_session.time.sleep", lambda _s: None)
    return faux


def reponses_onboarding(*, espaces=(("ws_1", "Siège"),), restants=7, webhook=("wh_1", "s" * 32)) -> dict:
    return {
        "GET /workspaces": lambda _r: httpx.Response(200, json={"data": [{"id": i, "name": n} for i, n in espaces]}),
        "GET /subscription": lambda _r: httpx.Response(
            200, json={"usage": {"remainingWebhooks": restants}, "current": {"type": "plus"}}
        ),
        "POST /webhooks": lambda _r: httpx.Response(201, json={"id": webhook[0], "secretKey": webhook[1]}),
        "DELETE /webhooks/wh_ancien": lambda _r: httpx.Response(204),
        f"DELETE /webhooks/{webhook[0]}": lambda _r: httpx.Response(204),
        "GET /webhooks": lambda _r: httpx.Response(200, json={"data": [{"id": webhook[0]}]}),
    }


def pdf_de(pages: int) -> bytes:
    """Un vrai PDF de `pages` pages A4, lisible par pdfplumber."""
    document = pypdfium2.PdfDocument.new()
    for _ in range(pages):
        document.new_page(595, 842)
    tampon = io.BytesIO()
    document.save(tampon)
    return tampon.getvalue()
