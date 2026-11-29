"""Lecture pdfplumber bornée au portail de dépôt.

`verdict_pdf` ne décompresse pas le flux de contenu des pages ; pdfplumber,
si. Mesuré : un PDF de 20 Ko (20 Mo de zéros compressés)
coûte 1,4 Go de mémoire en process, 200 Ko plus de 300 s. La lecture passe
donc d'abord par un sous-processus plafonné (512 Mo, 10 s) ; illisible
dans la borne, la pièce est acceptée et le contrôle s'abstient.

Constantes en `PDF_` : garde roster (deux capitales adjacentes)."""

import functools
import hashlib
import io
import sys
import uuid
import zlib

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from app.routers import depot, fiche_personne
from app.routers.depot import GardeParIp
from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot, securite_fichiers
from app.services.securite_fichiers import VERDICT_SAIN, lecture_pdf_bornee, verdict_pdf
from tests.factories import make_personne

PDF_TEXTE = b"BT /F1 12 Tf 72 720 Td (Bonjour) Tj ET"


def _pdf_une_page(flux: bytes) -> bytes:
    """PDF d'une page dont le contenu est `flux`, compressé FlateDecode."""
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(flux) + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(b"%d 0 obj\n" % numero + objet + b"\nendobj\n")
    debut_xref = sortie.tell()
    sortie.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1))
    for position in positions:
        sortie.write(b"%010d 00000 n \n" % position)
    sortie.write(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objets) + 1, debut_xref)
    )
    return sortie.getvalue()


def _pdf_ordinaire() -> bytes:
    return _pdf_une_page(zlib.compress(PDF_TEXTE))


def _flux_bombe(mega_octets: int) -> bytes:
    """`mega_octets` Mo de zéros ASCII compressés en un seul flux : sans
    allouer ces Mo ici (compression par blocs d'1 Mo)."""
    compresseur = zlib.compressobj(9)
    bloc = b"0" * (1024 * 1024)
    flux = b"".join(compresseur.compress(bloc) for _ in range(mega_octets))
    return flux + compresseur.flush()


def _pdf_bombe(mega_octets: int) -> bytes:
    return _pdf_une_page(_flux_bombe(mega_octets))


def _pdf_multi_pages(flux_par_page: list[bytes]) -> bytes:
    """PDF de N pages, chacune un flux compressé FlateDecode indépendant,
    sans police ni texte : `lecture_pdf_bornee` n'appelle que
    `page.extract_text()`, aucune ressource n'est nécessaire pour l'exercer
    page par page (sonde : pages saines puis une bombe loin dans le
    document)."""
    n = len(flux_par_page)
    numeros_pages = [3 + 2 * i for i in range(n)]
    kids = " ".join(f"{numero} 0 R" for numero in numeros_pages)
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode(),
    ]
    for flux in flux_par_page:
        contenu_numero = len(objets) + 2
        objets.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {contenu_numero} 0 R >>".encode()
        )
        objets.append(
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(flux) + flux + b"\nendstream"
        )
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(b"%d 0 obj\n" % numero + objet + b"\nendobj\n")
    debut_xref = sortie.tell()
    sortie.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1))
    for position in positions:
        sortie.write(b"%010d 00000 n \n" % position)
    sortie.write(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objets) + 1, debut_xref)
    )
    return sortie.getvalue()


def test_le_verdict_laisse_passer_une_bombe_de_contenu():
    """Pourquoi une seconde borne : le verdict (C11) ne lit que les objets."""
    assert verdict_pdf(_pdf_bombe(5)) == VERDICT_SAIN


def test_un_pdf_ordinaire_se_lit_dans_la_borne():
    assert lecture_pdf_bornee(_pdf_ordinaire()) is True


def test_une_bombe_lente_est_coupee_par_le_delai():
    """50 Mo de contenu : plus de 10 s de lecture sur toute machine mesurée
    (timeout à 10 s sous Linux, 2,75 s pour 20 Mo sur le Mac) ; un délai
    d'1 s la coupe partout."""
    assert lecture_pdf_bornee(_pdf_bombe(50), delai_secondes=1.0) is False


def test_une_bombe_apres_50_pages_saines_est_coupee():
    """Un plafond de 50 pages laisserait
    `lisible` rendre `True` sur un PDF dont la bombe n'arrive qu'en page 51.
    Le fils lit `PAGES_MAX_LECTURE` (200) pages."""
    pages = [zlib.compress(b"") for _ in range(50)] + [_flux_bombe(50)]
    pdf = _pdf_multi_pages(pages)
    assert lecture_pdf_bornee(pdf, delai_secondes=1.0) is False


@pytest.mark.skipif(sys.platform != "linux", reason="RLIMIT_AS honoré sous Linux seul (CI, box)")
def test_une_bombe_lourde_est_coupee_par_le_plafond_memoire():
    """1 Go décompressé sous 512 Mo : `MemoryError`, que pdfplumber
    ré-emballe en `PdfminerException` (mesuré : 0,45 s).
    Toute exception du fils vaut donc « illisible »."""
    assert lecture_pdf_bornee(_pdf_bombe(1024)) is False


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


@pytest.fixture
def stockage(monkeypatch) -> dict:
    contenus: dict[str, bytes] = {}
    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.enregistrer_piece",
        lambda piece_id, contenu, mime, extension: contenus.update(
            {f"pieces/{piece_id}{extension}": contenu}
        ),
    )
    return contenus


def _deposer(client: TestClient, session: SessionSql, contenu: bytes):
    personne = make_personne(session)
    _, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    return client.post(
        f"/api/v1/depot/{jeton}/pieces",
        files={"file": ("releve.pdf", contenu, "application/pdf")},
    )


def _codes_de_la_piece(session: SessionSql, contenu: bytes) -> list[str]:
    """La réponse ne rend pas l'id : la pièce se retrouve par son empreinte."""
    session.expire_all()
    piece = session.execute(
        sa.select(PieceDossier).where(PieceDossier.sha256 == hashlib.sha256(contenu).hexdigest())
    ).scalar_one()
    return list(
        session.execute(
            sa.select(VerdictPiece.code).where(VerdictPiece.piece_id == piece.id)
        ).scalars()
    )


def _interdire(monkeypatch, cible: str) -> None:
    def _leve(*_a, **_k):
        raise AssertionError(f"{cible} ne doit pas lire une pièce illisible")

    monkeypatch.setattr(cible, _leve)


def test_une_bombe_est_acceptee_sans_lecture_et_marquee_non_verifiable(
    client_anonyme, session, stockage, monkeypatch
):
    """Le délai réel est réduit à 1 s (mécanisme réel, pas un double) pour
    que le test ne dure pas 10 s ni n'alloue sur un poste sans RLIMIT_AS."""
    monkeypatch.setattr(
        depot,
        "lecture_pdf_bornee",
        functools.partial(securite_fichiers.lecture_pdf_bornee, delai_secondes=1.0),
    )
    _interdire(monkeypatch, "app.routers.depot.controle_depot.persister_verdicts")
    bombe = _pdf_bombe(50)

    reponse = _deposer(client_anonyme, session, bombe)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["recu"] is True
    assert reponse.json()["verdicts"] == []
    assert len(stockage) == 1
    assert _codes_de_la_piece(session, bombe) == ["controle_sans_conclusion"]
    # L'API répond encore : le fil de la requête n'a pas été pris.
    assert client_anonyme.get("/health").status_code == 200


def test_un_pdf_ordinaire_suit_le_controle_habituel(client_anonyme, session, stockage, monkeypatch):
    appels: list[str] = []
    vrai_controle = depot.controle_depot.persister_verdicts

    def _espion(*a, **k):
        appels.append("controle")
        return vrai_controle(*a, **k)

    monkeypatch.setattr("app.routers.depot.controle_depot.persister_verdicts", _espion)
    reponse = _deposer(client_anonyme, session, _pdf_ordinaire())
    assert reponse.status_code == 201, reponse.text
    assert appels == ["controle"]


def test_le_conseiller_depose_une_bombe_sans_relecture_et_marquee_non_verifiable(
    client, session, monkeypatch
):
    """Preuve dédiée au dépôt du conseiller (
    `POST /personnes/{id}/pieces`, `routers/fiche_personne.televerser_piece`) :
    même doctrine que le portail public - bombe ACCEPTÉE (201), aucune
    lecture en process, contrôle en abstention, l'API répond encore."""
    monkeypatch.setattr(
        fiche_personne,
        "lecture_pdf_bornee",
        functools.partial(securite_fichiers.lecture_pdf_bornee, delai_secondes=1.0),
    )
    monkeypatch.setattr(
        "app.routers.fiche_personne.stockage_documents.enregistrer_piece",
        lambda piece_id, contenu, mime, extension: None,
    )
    _interdire(monkeypatch, "app.routers.fiche_personne.controle_depot.persister_verdicts")
    personne = make_personne(session)
    bombe = _pdf_bombe(50)

    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/pieces",
        data={"type": "piece_identite"},
        files={"fichier": ("releve.pdf", bombe, "application/pdf")},
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["verdicts"] == []
    piece_id = uuid.UUID(reponse.json()["id"])
    codes = (
        session.execute(sa.select(VerdictPiece.code).where(VerdictPiece.piece_id == piece_id))
        .scalars()
        .all()
    )
    assert codes == ["controle_sans_conclusion"]
    # L'API répond encore : le fil de la requête n'a pas été pris.
    assert client.get("/health").status_code == 200


class _Fichier:
    """Double minimal d'`UploadFile` : les seuls attributs lus par le contrôle commun."""

    def __init__(self, contenu: bytes) -> None:
        self.filename = "attestation.pdf"
        self.content_type = "application/pdf"
        self.size = len(contenu)
        self.file = io.BytesIO(contenu)


def test_le_controle_commun_refuse_une_bombe_avant_toute_lecture(monkeypatch):
    """`controler_et_lire` ne doit pas passer que par
    le verdict (qui ne décompresse pas les pages). La lecture bornée du
    portail la refuse ici, 422."""
    from app.erreurs import ErreurApi
    from app.services import depot_fichier

    monkeypatch.setattr(
        depot_fichier,
        "lecture_pdf_bornee",
        functools.partial(securite_fichiers.lecture_pdf_bornee, delai_secondes=1.0),
    )
    with pytest.raises(ErreurApi) as refus:
        depot_fichier.controler_et_lire(_Fichier(_pdf_bombe(50)))  # type: ignore[arg-type]
    assert (refus.value.code, refus.value.http_status) == ("champs_invalides", 422)
    assert "trop lourd à lire" in refus.value.message

    # Le PDF ordinaire se lit avec le délai réel : une seconde ne suffit pas
    # au sous-processus pour importer pdfplumber sur un runner Linux chargé
    # (CI rouge sur un runner chargé).
    monkeypatch.undo()
    ordinaire = _pdf_ordinaire()
    assert depot_fichier.controler_et_lire(_Fichier(ordinaire))[0] == ordinaire  # type: ignore[arg-type]
