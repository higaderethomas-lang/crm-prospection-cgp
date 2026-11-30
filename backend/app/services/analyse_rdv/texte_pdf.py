"""Texte d'un transcript déposé en PDF.

Les CGP reçoivent souvent le transcript de leurs visios en PDF (export
Teams, Zoom, Tactiq...). `pdfplumber` est déjà une dépendance de
production (`lecture_pieces/texte_pdf.py`) : même idiome ici.
Extraction LOCALE et déterministe, aucun appel réseau : un PDF scanné
(sans couche texte) rend une chaîne vide, le routeur en fait une 422
claire plutôt que d'envoyer des pages d'images à l'analyse.
"""

import io

import pdfplumber

from app.services.lecture_pieces.texte_pdf import pages_liberees

# Plafond de lecture : un transcript de RDV ne fait jamais 200 pages, au-delà
# on s'arrête là (borne anti-PDF pathologique, pas une erreur).
_PAGES_MAX = 200


def extraire_texte_pdf(pdf: bytes) -> str:
    """Le texte des pages (200 au plus), pages séparées par une ligne vide.

    Chaîne vide si le PDF est illisible ou sans couche texte : l'appelant
    décide du message. `pdfplumber` lève large (PDF tronqué, chiffré,
    corrompu) : tout échec de lecture vaut « pas de texte ».
    """
    try:
        with pdfplumber.open(io.BytesIO(pdf)) as document:
            pages = [
                page.extract_text() or ""
                for page in pages_liberees(document, _PAGES_MAX)
            ]
    except Exception:  # noqa: BLE001 - pdfplumber lève large
        return ""
    return "\n\n".join(page.strip() for page in pages if page.strip()).strip()
