"""PDF actif aplati à toutes les portes de dépôt, nom de fichier sûr."""

import hashlib
import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.reglementaire import PieceDossier
from app.routers import depot
from app.routers.depot import GardeParIp
from tests.socle import ID_UTILISATEUR_DEV
from app.services import lien_depot
from app.services.securite_fichiers import (
    LIMITE_NOM_PIECE_OCTETS,
    VERDICT_ACTIF,
    VERDICT_SAIN,
    PdfRecu,
    _executer_borne,
    entete_disposition,
    nom_de_piece_sur,
    verdict_pdf,
)
from tests.factories import make_personne
from tests.test_depot_pdf_actif import (
    PDF_JAVASCRIPT,
    PDF_LANCEMENT_ECHAPPE,
    PDF_PAGES,
    PDF_SAIN,
    _pdf,
)
from tests.test_pieces_dossier import _mock_stockage_pieces


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


def _deposer_conseiller(client: TestClient, personne_id, contenu: bytes, nom: str = "releve.pdf"):
    return client.post(
        f"/api/v1/personnes/{personne_id}/pieces",
        data={"type": "autre"},
        files={"fichier": (nom, contenu, "application/pdf")},
    )


# --- PDF actif à la porte du conseiller -------------------------------------


def test_le_conseiller_depose_un_pdf_a_lancement_garde_en_images(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """La porte du conseiller ne passait par aucun verdict : un /Launch
    entrait tel quel. Il entre aplati, l'empreinte est celle du rendu."""
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")

    reponse = _deposer_conseiller(client, personne.id, PDF_LANCEMENT_ECHAPPE)

    assert reponse.status_code == 201, reponse.text
    (stocke,) = stockage.values()
    assert b"/Launch" not in stocke
    assert b"/DCTDecode" in stocke
    assert verdict_pdf(stocke) == VERDICT_SAIN
    piece = session.get(PieceDossier, uuid.UUID(reponse.json()["id"]))
    assert piece.sha256 == hashlib.sha256(stocke).hexdigest()
    assert piece.taille_octets == len(stocke)
    assert piece.mime == "application/pdf"


def test_l_aplatissement_rend_la_meme_empreinte(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Rendu déterministe : redéposé, le même PDF actif est reconnu comme
    déjà au dossier (la dédup tient)."""
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    assert _deposer_conseiller(client, personne.id, PDF_LANCEMENT_ECHAPPE).status_code == 201
    second = _deposer_conseiller(client, personne.id, PDF_LANCEMENT_ECHAPPE)
    assert second.status_code == 409, second.text
    assert second.json()["erreur"]["code"] == "piece_deja_presente"


def test_un_formulaire_a_script_entre_tel_quel(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    stockage = _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    assert _deposer_conseiller(client, personne.id, PDF_JAVASCRIPT).status_code == 201
    assert list(stockage.values()) == [PDF_JAVASCRIPT]


def test_un_pdf_actif_qui_ne_s_aplatit_pas_se_refuse(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    stockage = _mock_stockage_pieces(monkeypatch)
    monkeypatch.setattr(
        "app.services.securite_fichiers.aplatir_pdf_borne", lambda contenu: None
    )
    personne = make_personne(session, statut="client")
    reponse = _deposer_conseiller(client, personne.id, PDF_LANCEMENT_ECHAPPE)
    assert reponse.status_code == 422
    assert "ses pages ne se convertissent pas en images" in reponse.json()["erreur"]["message"]
    assert stockage == {}


def test_un_pdf_que_le_verdict_ne_tranche_pas_se_refuse(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Bombe de décompression au verdict (sous-processus tombé) : refus."""
    stockage = _mock_stockage_pieces(monkeypatch)
    monkeypatch.setattr(
        "app.services.depot_fichier.recevoir_pdf_borne", lambda contenu: PdfRecu(None, None)
    )
    personne = make_personne(session, statut="client")
    reponse = _deposer_conseiller(client, personne.id, PDF_SAIN)
    assert reponse.status_code == 422
    assert "n'a pas pu être vérifié" in reponse.json()["erreur"]["message"]
    assert stockage == {}


def _cible_gros_resultat(resultat) -> None:
    resultat.put(b"x" * 1_000_000)


def test_le_fils_rend_un_resultat_plus_gros_que_le_tube():
    """Un PDF aplati dépasse le tampon du tube : lu avant d'attendre le fils,
    il revient au lieu d'un None par délai dépassé."""
    assert _executer_borne(_cible_gros_resultat, (), delai_secondes=5) == b"x" * 1_000_000


# --- Nom de fichier sûr ------------------------------------------------------


def test_nom_de_piece_sur():
    assert nom_de_piece_sur("../../x‮fdp.pdf", ".pdf") == "xfdp.pdf"
    assert nom_de_piece_sur("cni.html", ".pdf") == "cni.pdf"
    assert nom_de_piece_sur("photo.JPEG", ".jpg") == "photo.JPEG"
    assert nom_de_piece_sur("scan", ".png") == "scan.png"
    assert nom_de_piece_sur(None, ".pdf", repli="piece-client") == "piece-client.pdf"
    assert nom_de_piece_sur("..", ".pdf") == "piece.pdf"
    long = nom_de_piece_sur("é" * 400 + ".pdf", ".pdf")
    assert len(long.encode("utf-8")) <= LIMITE_NOM_PIECE_OCTETS
    assert long.endswith(".pdf")


def test_l_en_tete_retire_les_bidirectionnels_d_un_nom_ancien():
    assert "%E2%80%AE" not in entete_disposition("x‮fdp.pdf")


@pytest.fixture
def stockage_portail(monkeypatch) -> dict:
    contenus: dict[str, bytes] = {}
    monkeypatch.setattr(
        "app.routers.depot.stockage_documents.enregistrer_piece",
        lambda piece_id, contenu, mime, extension: contenus.update(
            {f"pieces/{piece_id}{extension}": contenu}
        ),
    )
    monkeypatch.setattr(
        "app.routers.fiche_personne.stockage_documents.lire_piece", lambda chemin: contenus.get(chemin)
    )
    return contenus


def _deposer_portail(client: TestClient, session: SessionSql, nom: str):
    personne = make_personne(session)
    _, jeton = lien_depot.creer_lien(session, personne.id, cree_par=ID_UTILISATEUR_DEV)
    reponse = client.post(
        f"/api/v1/depot/{jeton}/pieces",
        files={"file": (nom, PDF_SAIN, "application/octet-stream")},
    )
    assert reponse.status_code == 201, reponse.text
    return session.execute(
        sa.select(PieceDossier).where(PieceDossier.personne_id == personne.id)
    ).scalar_one()


def test_le_portail_enregistre_un_nom_sans_chemin_ni_bidirectionnel(
    client_anonyme: TestClient, session: SessionSql, stockage_portail
) -> None:
    piece = _deposer_portail(client_anonyme, session, "../../x‮fdp.pdf")
    assert piece.nom_fichier == "xfdp.pdf"


def test_le_portail_borne_un_nom_de_400_caracteres(
    client_anonyme: TestClient, session: SessionSql, stockage_portail
) -> None:
    piece = _deposer_portail(client_anonyme, session, "a" * 400 + ".pdf")
    assert len(piece.nom_fichier.encode("utf-8")) <= LIMITE_NOM_PIECE_OCTETS
    assert piece.nom_fichier.endswith(".pdf")


def test_un_pdf_nomme_html_se_sert_en_pdf(
    client_anonyme: TestClient, client: TestClient, session: SessionSql, stockage_portail
) -> None:
    piece = _deposer_portail(client_anonyme, session, "cni.html")
    assert piece.nom_fichier == "cni.pdf"
    reponse = client.get(f"/api/v1/pieces/{piece.id}/contenu")
    assert reponse.status_code == 200
    assert reponse.headers["content-disposition"] == 'attachment; filename="cni.pdf"'


def test_le_conseiller_enregistre_un_nom_sur(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_pieces(monkeypatch)
    personne = make_personne(session, statut="client")
    reponse = _deposer_conseiller(client, personne.id, PDF_SAIN, nom="../../x‮fdp.pdf")
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["nom_fichier"] == "xfdp.pdf"


# --- Contournements connus de la règle réseau -------------------------------


def _pdf_lancement_derriere_une_entree_faussee() -> bytes:
    """L'entrée de table de l'objet 4 (/Launch) pointe à côté : pdfminer ne
    le lit pas, un lecteur qui répare la table le retrouve."""
    sain = _pdf(
        "<< /Type /Catalog /Pages 2 0 R /OpenAction 4 0 R >>",
        *PDF_PAGES,
        "<< /S /Launch /F (calc.exe) >>",
    )
    # « startxref » contient aussi « xref » : la table est la première.
    tete, _, table = sain.partition(b"\nxref\n")
    lignes = table.split(b"\n")
    lignes[5] = b"%010d 00000 n " % 1
    return tete + b"\nxref\n" + b"\n".join(lignes)


@pytest.mark.parametrize(
    "contenu",
    [
        _pdf_lancement_derriere_une_entree_faussee(),
        _pdf(
            "<< /Type /Catalog /Pages 2 0 R /OpenAction "
            r"<< /S /GoToR /F (\\/hote/x.pdf) /D [0 /Fit] >> >>",
            *PDF_PAGES,
        ),
        _pdf(
            "<< /Type /Catalog /Pages 2 0 R /OpenAction "
            "<< /S /GoToR /F <efbbbf5c5c686f74655c782e706466> /D [0 /Fit] >> >>",
            *PDF_PAGES,
        ),
    ],
    ids=["entree_faussee", "chemin_mixte", "bom_utf8"],
)
def test_les_contournements_de_la_revue_sont_actifs(contenu):
    assert verdict_pdf(contenu) == VERDICT_ACTIF


def test_un_rendu_trop_lourd_n_est_pas_garde(monkeypatch):
    """Le rendu s'arrête au-delà du plafond : le PDF actif est refusé."""
    from app.services import securite_fichiers

    assert securite_fichiers.aplatir_pdf(PDF_LANCEMENT_ECHAPPE) is not None
    monkeypatch.setattr(securite_fichiers, "TAILLE_MAX_APLATI_OCTETS", 10)
    assert securite_fichiers.aplatir_pdf(PDF_LANCEMENT_ECHAPPE) is None


