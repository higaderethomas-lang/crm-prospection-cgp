"""Couche texte d'une pièce déposée, en local et sans réseau.

Premier étage de la lecture déterministe : un PDF « numérique » (facture
téléchargée chez un fournisseur, pièce d'identité scannée par un logiciel
qui océrise à l'enregistrement) porte une couche texte qu'on lit
directement, gratuitement, en quelques millisecondes. C'est ce qui permet
de contrôler une pièce À L'INSTANT DU DÉPÔT plutôt qu'après un aller-retour
chez un fournisseur d'IA.

`pdfplumber` est déjà utilisé dans le repo (transcripts
`services/analyse_rdv/texte_pdf.py`) : même idiome, aucune dépendance nouvelle.

**Pour une IMAGE, ce module ne rend RIEN, volontairement.** Il n'y a pas
d'OCR local : en installer un (tesseract et ses données de langue) pour
lire une photo de CNI ferait entrer une dépendance système dans l'image
Docker et une qualité de lecture invérifiable dans un verdict bloquant.
Une photo n'est donc pas lue ici, `lire_piece` rend None, aucun verdict
n'est émis, et l'IA prend le relais. Ne jamais faire dire à ce
module « pièce conforme » : il ne sait dire que « voilà le texte » ou
« je n'ai pas de texte ».
"""

from __future__ import annotations

import io
from collections.abc import Iterator

import pdfplumber

# Plafond de lecture. Une pièce justificative fait quelques pages ; au-delà
# on s'arrête là (borne anti-PDF pathologique, pas une erreur). Même esprit
# que le plafond des transcripts, resserré : un justificatif de domicile de
# 50 pages n'existe pas.
_PAGES_MAX = 50


def pages_liberees(document, maximum: int | None = None) -> Iterator:
    """Les pages d'un PDF ouvert par pdfplumber, chacune fermée dès que
    l'appelant passe à la suivante (ou sort de la boucle).

    pdfplumber garde les objets de chaque page lue (caractères, mise en
    page, mots) tant que le fichier est ouvert : sans fermeture, le pic
    mémoire croît avec le nombre de pages. Mesuré sur un PDF
    texte de 80 pages : 924 Mo sans `page.close()`, 14 Mo avec, même texte.
    `Page.close` vide le cache de la page (`flush_cache`) et celui de sa
    carte de texte. Tout lecteur pdfplumber du back passe par ici (cas vu :
    un worker tué par le noyau, pic de 1 295 Mo ramené à 19 Mo)."""
    for page in document.pages[:maximum]:
        try:
            yield page
        finally:
            page.close()


def extraire_texte(contenu: bytes, mime: str) -> str | None:
    """Texte du PDF, ou None quand il n'y a rien à lire localement.

    None couvre trois cas qui se traitent pareil (on ne conclut pas) : le
    fichier n'est pas un PDF (image, format inconnu), le PDF est illisible
    (tronqué, chiffré, corrompu), le PDF est un scan sans couche texte.

    Aucun seuil de volume minimal : une
    pièce d'identité scannée peut n'avoir que sa bande MRZ pour toute
    couche texte, une centaine de caractères, et c'est justement la lecture
    la plus sûre qui soit. La sévérité est portée par les lecteurs en aval
    (clés de contrôle MRZ, motifs de libellés), pas par un compte de
    caractères qui rejetterait le bon cas.
    """
    if "pdf" not in (mime or "").lower():
        return None
    try:
        with pdfplumber.open(io.BytesIO(contenu)) as document:
            pages = [
                page.extract_text() or ""
                for page in pages_liberees(document, _PAGES_MAX)
            ]
    except Exception:  # noqa: BLE001 - pdfplumber lève large
        return None
    texte = "\n\n".join(page.strip() for page in pages if page.strip()).strip()
    return texte or None


def compter_pages(contenu: bytes, mime: str) -> int | None:
    """Nombre de pages du PDF, ou None quand la question ne se tranche pas.

    Le compte est STRUCTUREL : il ne dépend ni de la couche texte ni d'un
    OCR, donc il se rend sur un scan comme sur une photo passée en PDF.
    C'est ce qui permet de dire à un client qu'il n'a envoyé qu'une face
    de sa carte d'identité alors même qu'on ne sait pas la lire.

    None quand ce n'est pas un PDF ou qu'il est illisible : même doctrine
    que le reste du module, on ne devine pas.
    """
    if "pdf" not in (mime or "").lower():
        return None
    try:
        with pdfplumber.open(io.BytesIO(contenu)) as document:
            return len(document.pages)
    except Exception:  # noqa: BLE001 - pdfplumber lève large
        return None
