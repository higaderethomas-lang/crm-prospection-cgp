"""Le Chromium du produit n'exécute aucun script et ne sort pas sur le réseau.

Un `contenu_html` de brouillon est libre : sans ces deux gardes, une
`<iframe src="http://api:8000/...">` ou un `fetch` en JS chargeait une cible
interne au rendu et l'imprimait dans le PDF (SSRF avec lecture). Ce test
monte un serveur HTTP local et vérifie qu'aucune requête ne l'atteint, par
le navigateur du produit (`page_imprimee`), jamais un Chromium lancé ici
(`test_moteur_de_rendu` le refuserait).
"""

import http.server
import io
import threading
import time

import pytest
from pdfminer.high_level import extract_text
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from app.services.navigateur import DELAI_PAGE_MS, page_imprimee

# PNG 1x1 transparent : une ressource `data:` doit continuer de se charger
# (logos et polices des documents sont embarqués ainsi).
PNG_DATA = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42"
    "mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


@pytest.fixture
def serveur_interne():
    """Un serveur HTTP local qui note chaque chemin demandé."""
    touches: list[str] = []

    class Gestionnaire(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - nom imposé par http.server
            touches.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"SECRET-INTERNE")

        def log_message(self, *args):
            pass

    serveur = http.server.HTTPServer(("127.0.0.1", 0), Gestionnaire)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{serveur.server_port}", touches
    serveur.shutdown()


def test_aucune_requete_ne_sort_et_aucun_script_ne_tourne(serveur_interne):
    base, touches = serveur_interne
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<style>.fond{{background:url({base}/css)}}</style>"
        f"<link rel='prefetch' href='{base}/prefetch'></head><body>"
        "<p id='cible'>avant</p>"
        f"<img src='{base}/img'><iframe src='{base}/iframe'></iframe>"
        f"<img id='embarquee' src='{PNG_DATA}'>"
        "<div class='fond'>x</div>"
        "<script>document.getElementById('cible').textContent='script';"
        f"fetch('{base}/fetch')</script>"
        "</body></html>"
    )
    with page_imprimee(html) as page:
        texte = page.evaluate("() => document.getElementById('cible').textContent")
        largeur = page.evaluate("() => document.getElementById('embarquee').naturalWidth")
        pdf = page.pdf(print_background=True, prefer_css_page_size=True)

    assert touches == [], f"le rendu a joint le réseau : {touches}"
    assert texte == "avant", "un script de la page s'est exécuté"
    assert largeur == 1, "une image data: doit toujours se charger"
    assert pdf.startswith(b"%PDF-")


def test_un_fichier_local_n_est_ni_charge_ni_bloquant():
    """`<iframe src="file://...">` était signalé comme faisant pendre Chromium.
    Non reproduit (Mac et image Linux) : Chromium refuse `file:` depuis la page
    du produit, avant le réseau (une route Playwright ne le voit même pas). Ce
    test épingle ce comportement : rendu rapide, aucun contenu de fichier."""
    html = (
        "<!doctype html><html><body><p>debut</p>"
        "<iframe style='width:600px;height:400px' src='file:///etc/passwd'></iframe>"
        "<iframe src='file://'></iframe><iframe src='file:///'></iframe>"
        "<img src='file:///etc/passwd'><object data='file:///etc/hosts'></object>"
        "<embed src='file:///etc/passwd'></body></html>"
    )
    debut = time.monotonic()
    with page_imprimee(html) as page:
        pdf = page.pdf(print_background=True, prefer_css_page_size=True)
    duree = time.monotonic() - debut
    texte = extract_text(io.BytesIO(pdf))
    assert duree < 15, f"rendu en {duree:.1f} s"
    assert "root:" not in texte
    assert "localhost" not in texte


def test_une_attente_de_page_est_bornee_a_quinze_secondes():
    """Sans borne, une attente de page vaut 30 s (défaut Playwright) et le
    fil d'impression reste pris jusqu'à `DELAI_IMPRESSION` (120 s) si
    Chromium ne rend plus la main. La page du produit borne ses attentes."""
    assert DELAI_PAGE_MS == 15_000
    with page_imprimee("<p>x</p>") as page:
        debut = time.monotonic()
        with pytest.raises(PlaywrightTimeoutError):
            page.wait_for_selector("#absent", state="attached")
        duree = time.monotonic() - debut
    assert 14 <= duree < 60, f"attente de {duree:.1f} s"
