"""Chiffrement des secrets stockés en base (app/services/chiffrement.py).
Aucune DB : clé de test posée par monkeypatch, jamais celle du poste."""

import pytest
from cryptography.fernet import Fernet

from app.config import reglages
from app.services import chiffrement


@pytest.fixture
def cle_chiffrement_posee(monkeypatch):
    monkeypatch.setattr(
        reglages, "cle_chiffrement_secrets", Fernet.generate_key().decode()
    )


def test_chiffrer_puis_dechiffrer_rend_la_valeur_d_origine(cle_chiffrement_posee):
    chiffre = chiffrement.chiffrer("ma-cle-secrete")
    assert chiffrement.dechiffrer(chiffre) == "ma-cle-secrete"


def test_chiffrer_produit_des_octets_illisibles(cle_chiffrement_posee):
    chiffre = chiffrement.chiffrer("ma-cle-secrete")
    assert b"ma-cle-secrete" not in chiffre


def test_sans_cle_de_chiffrement_leve_une_erreur_claire(monkeypatch):
    monkeypatch.setattr(reglages, "cle_chiffrement_secrets", None)
    with pytest.raises(chiffrement.CleChiffrementAbsente):
        chiffrement.chiffrer("x")
