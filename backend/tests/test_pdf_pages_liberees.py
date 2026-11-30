"""Chaque page d'un PDF se libère dès qu'elle est lue.

pdfplumber garde les objets de chaque page lue tant que le fichier est
ouvert : la lecture d'un PDF de 8,9 Mo peut monter à plus d'un gigaoctet de
pic, une vingtaine de mégaoctets une fois chaque page fermée. Sur le PDF texte
de 80 pages ci-dessous, sans le correctif, le pic va de 250 à 410 Mo selon le
lecteur. Chaque lecteur pdfplumber du back doit rester sous 100 Mo.
"""

import io
import queue
import tracemalloc

import pytest

from app.services import securite_fichiers
from app.services.analyse_rdv import texte_pdf as texte_pdf_rdv
from app.services.lecture_pieces import texte_pdf as texte_pdf_pieces

PIC_MAX_OCTETS = 100 * 1024 * 1024
PAGES = 80


def _pdf_texte(n_pages: int = PAGES, lignes: int = 30) -> bytes:
    """PDF texte de `n_pages` pages, `lignes` lignes chacune, écrit à la main
    (aucune bibliothèque d'écriture PDF en dépendance)."""
    objets = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    enfants = " ".join(f"{3 + 2 * i} 0 R" for i in range(n_pages))
    objets.append(f"<< /Type /Pages /Kids [{enfants}] /Count {n_pages} >>".encode())
    police = 3 + 2 * n_pages
    for i in range(n_pages):
        texte = ["BT /F1 7 Tf 20 820 Td 9 TL"]
        for ligne in range(lignes):
            texte.append(
                f"(FR00{i:04d}{ligne:04d} Fonds Actions Europe Croissance part C"
                " EUR  1,85 %  SRI 4  art. 8) '"
            )
        texte.append("ET")
        flux = "\n".join(texte).encode()
        objets.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources"
            f" << /Font << /F1 {police} 0 R >> >> /Contents {4 + 2 * i} 0 R >>".encode()
        )
        objets.append(b"<< /Length %d >>\nstream\n" % len(flux) + flux + b"\nendstream")
    objets.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    decalages = []
    for numero, objet in enumerate(objets, 1):
        decalages.append(sortie.tell())
        sortie.write(f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n")
    xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode())
    for decalage in decalages:
        sortie.write(f"{decalage:010d} 00000 n \n".encode())
    sortie.write(
        f"trailer << /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    )
    return sortie.getvalue()


@pytest.fixture(scope="module")
def pdf_80_pages() -> bytes:
    return _pdf_texte()


def _lecture_bornee_en_process(contenu: bytes, monkeypatch) -> bool:
    """La cible du sous-processus de `lecture_pdf_bornee`, jouée en process :
    sans le plafond RLIMIT_AS, qui frapperait le process de pytest."""
    monkeypatch.setattr(securite_fichiers, "_plafonner_memoire", lambda _: None)
    resultat: queue.Queue = queue.Queue()
    securite_fichiers._cible_lecture_pdf(contenu, 0, resultat)
    return resultat.get_nowait()


LECTEURS = {
    "securite_fichiers._cible_lecture_pdf": _lecture_bornee_en_process,
    "analyse_rdv.texte_pdf.extraire_texte_pdf": lambda c, _: texte_pdf_rdv.extraire_texte_pdf(c),
    "lecture_pieces.texte_pdf.extraire_texte": lambda c, _: texte_pdf_pieces.extraire_texte(
        c, "application/pdf"
    ),
}


@pytest.mark.parametrize("nom", list(LECTEURS))
def test_lecteur_pdf_sous_100_mo_sur_80_pages(nom, pdf_80_pages, monkeypatch):
    tracemalloc.start()
    try:
        lu = LECTEURS[nom](pdf_80_pages, monkeypatch)
        _, pic = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert lu, f"{nom} n'a rien lu"
    assert pic < PIC_MAX_OCTETS, f"{nom} : pic de {pic / 1e6:.0f} Mo"


def test_pages_liberees_ferme_chaque_page_avant_la_suivante(pdf_80_pages, monkeypatch):
    """Le helper ferme la page rendue avant de rendre la suivante, et
    s'arrête au plafond demandé."""
    import pdfplumber
    import pdfplumber.page

    journal: list[tuple[str, int]] = []
    fermer = pdfplumber.page.Page.close

    def close(self):
        journal.append(("ferme", self.page_number))
        return fermer(self)

    monkeypatch.setattr(pdfplumber.page.Page, "close", close)

    with pdfplumber.open(io.BytesIO(pdf_80_pages)) as document:
        for page in texte_pdf_pieces.pages_liberees(document, maximum=3):
            journal.append(("lit", page.page_number))
        # Relevé avant la sortie du `with` : `PDF.close` referme toutes ses pages.
        pendant_la_lecture = list(journal)

    assert pendant_la_lecture == [
        ("lit", 1), ("ferme", 1), ("lit", 2), ("ferme", 2), ("lit", 3), ("ferme", 3),
    ]
