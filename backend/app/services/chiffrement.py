"""Chiffrement symétrique des secrets stockés en base (Fernet). Générique :
n'importe quelle colonne "secret d'un utilisateur" (identifiants Yousign,
jetons Google) passe par ici, jamais par un chiffrement
maison.

La clé de chiffrement (`reglages.cle_chiffrement_secrets`) est un secret
serveur, jamais dans le repo, jamais en base : sans elle, aucun secret
stocké n'est lisible même avec un accès direct à Postgres.
"""

from cryptography.fernet import Fernet, InvalidToken

from app.config import reglages


class CleChiffrementAbsente(Exception):
    """`CLE_CHIFFREMENT_SECRETS` n'est pas posée : lever tôt et clairement,
    jamais un secret stocké en clair par défaut."""


def _fernet() -> Fernet:
    if not reglages.cle_chiffrement_secrets:
        raise CleChiffrementAbsente(
            "CLE_CHIFFREMENT_SECRETS n'est pas configurée."
        )
    return Fernet(reglages.cle_chiffrement_secrets.encode())


def chiffrer(valeur: str) -> bytes:
    return _fernet().encrypt(valeur.encode())


def dechiffrer(valeur_chiffree: bytes) -> str:
    try:
        return _fernet().decrypt(valeur_chiffree).decode()
    except InvalidToken as exc:
        raise ValueError(
            "Valeur chiffrée illisible (mauvaise clé ou donnée corrompue)."
        ) from exc
