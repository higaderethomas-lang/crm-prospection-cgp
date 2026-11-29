"""Stockage disque (`app/services/stockage_fichiers.py`)."""

import pytest

from app.config import reglages
from app.services import stockage_fichiers
from app.services.stockage_fichiers import CheminRefuse


@pytest.fixture(autouse=True)
def racine_temporaire(tmp_path, monkeypatch):
    monkeypatch.setattr(reglages, "stockage_dossier", str(tmp_path / "fichiers"))
    return tmp_path / "fichiers"


def test_aller_retour_et_type(racine_temporaire) -> None:
    stockage_fichiers.televerser("documents", "pieces/a.pdf", b"%PDF-1.7", "application/pdf")
    assert (racine_temporaire / "documents" / "pieces" / "a.pdf").read_bytes() == b"%PDF-1.7"
    assert stockage_fichiers.telecharger("documents", "pieces/a.pdf") == (
        b"%PDF-1.7",
        "application/pdf",
    )


def test_ecrase_la_meme_cle() -> None:
    stockage_fichiers.televerser("photos", "p1", b"un", "image/png")
    stockage_fichiers.televerser("photos", "p1", b"deux", "image/jpeg")
    assert stockage_fichiers.telecharger("photos", "p1") == (b"deux", "image/jpeg")


def test_absent_rend_none() -> None:
    assert stockage_fichiers.telecharger("photos", "inconnue") is None


def test_supprimer_idempotent() -> None:
    stockage_fichiers.televerser("photos", "p2", b"x", "image/png")
    stockage_fichiers.supprimer("photos", "p2")
    stockage_fichiers.supprimer("photos", "p2")
    assert stockage_fichiers.telecharger("photos", "p2") is None


def test_creer_bucket_si_absent_idempotent(racine_temporaire) -> None:
    stockage_fichiers.creer_bucket_si_absent("signatures")
    stockage_fichiers.creer_bucket_si_absent("signatures")
    assert (racine_temporaire / "signatures").is_dir()


@pytest.mark.parametrize(
    "bucket, cle",
    [
        ("documents", "../evasion"),
        ("documents", "pieces/../../evasion"),
        ("documents", "/etc/passwd"),
        ("documents", ""),
        ("documents", "a\x00b"),
        ("documents", "a//b"),
        ("documents", "x.type"),
        ("..", "cle"),
        ("a/b", "cle"),
        ("", "cle"),
    ],
)
def test_chemins_hors_racine_refuses(bucket: str, cle: str, racine_temporaire) -> None:
    with pytest.raises(CheminRefuse):
        stockage_fichiers.televerser(bucket, cle, b"x", "text/plain")
    with pytest.raises(CheminRefuse):
        stockage_fichiers.telecharger(bucket, cle)
    with pytest.raises(CheminRefuse):
        stockage_fichiers.supprimer(bucket, cle)
    assert not (racine_temporaire.parent / "evasion").exists()


def test_lien_symbolique_vers_l_exterieur_refuse(racine_temporaire, tmp_path) -> None:
    (racine_temporaire / "documents").mkdir(parents=True)
    dehors = tmp_path / "dehors"
    dehors.mkdir()
    (racine_temporaire / "documents" / "lien").symlink_to(dehors)
    with pytest.raises(CheminRefuse):
        stockage_fichiers.televerser("documents", "lien/x", b"x", "text/plain")
