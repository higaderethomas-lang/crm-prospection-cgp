"""Règles de conformité d'une pièce, sans lecture du
contenu : le compte des faces et l'abstention."""

from types import SimpleNamespace

from app.services import conformite_pieces
from app.services.conformite_pieces import (
    CODE_FACE_MANQUANTE,
    CODE_SANS_CONCLUSION,
    compter_faces,
    controler,
    est_piece_identite,
)
from tests.test_depot_conformite import JPEG, PDF_DEUX_PAGES, PDF_UNE_PAGE


def test_une_face_seule_est_un_avertissement_avec_texte_client():
    (verdict,) = controler(1)
    assert verdict.code == CODE_FACE_MANQUANTE
    assert verdict.gravite == "avertissement"
    assert verdict.texte_client


def test_deux_faces_ou_rien_a_compter_rend_l_abstention():
    for faces in (2, 3, None):
        (verdict,) = controler(faces)
        assert verdict.code == CODE_SANS_CONCLUSION
        assert verdict.gravite == "information"
        assert verdict.texte_client is None


def test_aucun_verdict_n_est_bloquant():
    for faces in (None, 0, 1, 2):
        assert all(v.gravite != "bloquant" for v in controler(faces))


def test_le_compte_des_faces_est_structurel():
    assert compter_faces(PDF_UNE_PAGE, "application/pdf") == 1
    assert compter_faces(PDF_DEUX_PAGES, "application/pdf") == 2
    assert compter_faces(JPEG, "image/jpeg") == 1
    assert compter_faces(b"%PDF-1.4 tronque", "application/pdf") is None
    assert compter_faces(b"texte", "text/plain") is None


def test_le_type_declare_fait_la_piece_d_identite():
    assert est_piece_identite(SimpleNamespace(type_piece="piece_identite", type="autre"))
    assert est_piece_identite(SimpleNamespace(type_piece=None, type="piece_identite"))
    assert not est_piece_identite(SimpleNamespace(type_piece=None, type="autre"))
    assert not est_piece_identite(SimpleNamespace(type_piece="rib", type="autre"))
    assert conformite_pieces.FACES_CARTE_IDENTITE == 2
