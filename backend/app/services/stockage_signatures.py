"""Images de la signature de mail (photo du conseiller, logo), bucket disque
`signatures` (`app/services/stockage_fichiers.py`). La clé d'objet est
`{image_id}{extension}`.

Ces images partent dans des mails et sont chargées par des clients qui ne
s'authentifient pas : elles sortent par une route PUBLIQUE de notre API
(`app/routers/signatures.py`), gardée par l'identifiant non devinable de
l'image, avec le type normalisé déduit des octets.

Aucune validation ici : la taille et le type sont contrôlés AU ROUTEUR, sur
les octets (`app/services/securite_fichiers.py`).
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from app.config import reglages
from app.erreurs import ErreurApi
from app.services import stockage_fichiers

BUCKET = "signatures"

_journal = logging.getLogger(__name__)


@contextmanager
def _relayer_pannes_storage(action: str) -> Iterator[None]:
    """Une panne disque n'est pas un bug de l'API : 503 rejouable, détail
    journalisé côté serveur seulement (même garde que `stockage_documents`)."""
    try:
        yield
    except OSError as exc:
        _journal.error("Stockage indisponible (%s) : %s", action, exc)
        raise ErreurApi(
            "stockage_indisponible",
            "Stockage des images momentanément indisponible.",
            503,
            {"action": action},
        ) from exc


def cle(image_id: uuid.UUID, extension: str) -> str:
    return f"{image_id}{extension}"


def enregistrer(
    image_id: uuid.UUID, contenu: bytes, mime: str, extension: str
) -> None:
    with _relayer_pannes_storage("enregistrement"):
        stockage_fichiers.televerser(BUCKET, cle(image_id, extension), contenu, mime)


def lire(image_id: uuid.UUID, extension: str) -> bytes | None:
    """Contenu de l'image, ou None si l'objet n'existe pas (le
    routeur en fait un 404 : une ligne sans objet est un dépôt à moitié
    passé, jamais une erreur serveur)."""
    with _relayer_pannes_storage("lecture"):
        trouve = stockage_fichiers.telecharger(BUCKET, cle(image_id, extension))
    return trouve[0] if trouve is not None else None


def supprimer(image_id: uuid.UUID, extension: str) -> None:
    """Retire l'objet. Idempotent : un objet déjà absent n'est pas une
    erreur. La ligne `image_signature` est la vérité, l'objet la suit."""
    with _relayer_pannes_storage("suppression"):
        stockage_fichiers.supprimer(BUCKET, cle(image_id, extension))


def id_de_l_url(url: str) -> uuid.UUID | None:
    """L'identifiant d'une image DÉPOSÉE, lu dans l'URL que porte la
    signature, ou None pour toute autre URL (image externe,
    vide). Lu sur le chemin et non sur `APP_URL_PUBLIQUE` : une adresse
    publique changée depuis le dépôt ne doit pas rendre l'image
    introuvable."""
    _, separateur, fin = (url or "").partition("/api/v1/images-signature/")
    if not separateur:
        return None
    try:
        return uuid.UUID(fin.strip("/"))
    except ValueError:
        return None


def url_publique(image_id: uuid.UUID) -> str:
    """L'URL que porte le `<img src>` de la signature. Composée de
    `APP_URL_PUBLIQUE` (backend/README.md), comme les liens de dépôt :
    l'URL doit s'ouvrir depuis N'IMPORTE QUELLE boîte mail, pas seulement
    depuis l'origine du front. Seul endroit qui compose cette URL."""
    base = reglages.app_url_publique.rstrip("/")
    return f"{base}/api/v1/images-signature/{image_id}"


