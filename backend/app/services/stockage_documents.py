"""Stockage des PDF de documents réglementaires générés (DER, lettre de
mission, bilan, LCB-FT) et des pièces justificatives du dossier client.

Bucket disque `documents` (`app/services/stockage_fichiers.py`). Le front ne
lit jamais le disque : tout passe par l'API. La clé d'un document est
`{document_id}.pdf`, sa version signée `{document_id}-signe.pdf`, une pièce
`pieces/{piece_id}{extension}`.

Deux provenances de contenu, à ne pas confondre :

- les PDF réglementaires viennent de notre propre rendu (`rendre_pdf`), rien
  du client n'y entre ;
- les pièces justificatives viennent intégralement du client. Elles sont
  validées en amont (MIME sur liste blanche, taille bornée) avant d'arriver
  ici : ce module ne revalide rien, il écrit ce qu'on lui donne.
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from app.erreurs import ErreurApi
from app.services import stockage_fichiers

BUCKET = "documents"
CONTENT_TYPE = "application/pdf"

_journal = logging.getLogger(__name__)


@contextmanager
def _relayer_pannes_storage(action: str) -> Iterator[None]:
    """Une panne disque (droits, disque plein) n'est pas un bug de l'API :
    sortie unique en 503 `stockage_indisponible`, le détail journalisé côté
    serveur seulement."""
    try:
        yield
    except OSError as exc:
        _journal.error("Stockage indisponible (%s) : %s", action, exc)
        raise ErreurApi(
            "stockage_indisponible",
            "Stockage des documents momentanément indisponible.",
            503,
            {"action": action},
        ) from exc


def _enregistrer_objet(cle: str, contenu: bytes, mime: str) -> None:
    with _relayer_pannes_storage("enregistrement"):
        stockage_fichiers.televerser(BUCKET, cle, contenu, mime)


def _lire_objet(cle: str) -> bytes | None:
    with _relayer_pannes_storage("lecture"):
        objet = stockage_fichiers.telecharger(BUCKET, cle)
    return None if objet is None else objet[0]


def enregistrer_pdf(document_id: uuid.UUID, contenu: bytes) -> None:
    """Écrit le PDF finalisé du document (écrase la même clé)."""
    _enregistrer_objet(f"{document_id}.pdf", contenu, CONTENT_TYPE)


def _cle_pdf_signe(document_id: uuid.UUID) -> str:
    return f"{document_id}-signe.pdf"


def enregistrer_pdf_signe(document_id: uuid.UUID, contenu: bytes) -> None:
    """Le PDF SIGNÉ rendu par le prestataire, sous sa clé dédiée. La
    finalisation reste intacte sous `{id}.pdf` : c'est elle qui part en
    signature, et l'écraser rendrait un renvoi impossible. Les deux versions
    coexistent, `lire_pdf_officiel` choisit."""
    _enregistrer_objet(_cle_pdf_signe(document_id), contenu, CONTENT_TYPE)


def lire_pdf(document_id: uuid.UUID) -> bytes | None:
    """Contenu du PDF finalisé, `None` s'il n'existe pas (le routeur en fait
    un 404)."""
    return _lire_objet(f"{document_id}.pdf")


def lire_pdf_signe(document_id: uuid.UUID) -> bytes | None:
    """Le PDF signé rapatrié du prestataire, `None` s'il n'existe pas (cas
    normal d'un document signé à la main ou pas encore conclu)."""
    return _lire_objet(_cle_pdf_signe(document_id))


def lire_pdf_officiel(document_id: uuid.UUID) -> tuple[bytes, bool] | None:
    """La version LA PLUS OFFICIELLE du document : le PDF signé s'il existe,
    sinon la finalisation. Rend `(contenu, signe)`, ou `None` si aucun PDF
    n'existe (document pas encore finalisé)."""
    signe = lire_pdf_signe(document_id)
    if signe is not None:
        return signe, True
    contenu = lire_pdf(document_id)
    if contenu is None:
        return None
    return contenu, False


def _cle_piece(piece_id: uuid.UUID, extension: str) -> str:
    return f"pieces/{piece_id}{extension}"


def enregistrer_piece(
    piece_id: uuid.UUID, contenu: bytes, mime: str, extension: str
) -> None:
    """Écrit une pièce justificative sous le préfixe `pieces/`."""
    _enregistrer_objet(_cle_piece(piece_id, extension), contenu, mime)


def enregistrer_piece_cabinet(piece_id: uuid.UUID, contenu: bytes, mime: str) -> str:
    """Une pièce de conformité du cabinet, même dépôt que les pièces du
    dossier, préfixe `pieces-cabinet/`. Clé par pièce, sans extension : le
    type est en base (`piece_cabinet.mime`). Rend la clé que la ligne garde."""
    cle = f"pieces-cabinet/{piece_id}"
    _enregistrer_objet(cle, contenu, mime)
    return cle


def supprimer_piece(chemin: str) -> None:
    """Retire l'objet. Le chemin vient de la base, jamais de l'appelant.
    Idempotent : un objet déjà absent n'est pas une erreur."""
    with _relayer_pannes_storage("suppression"):
        stockage_fichiers.supprimer(BUCKET, chemin)


def lire_piece(chemin: str) -> bytes | None:
    """Contenu d'une pièce, `None` si l'objet n'existe pas. Le chemin vient de
    la base, jamais de l'appelant."""
    return _lire_objet(chemin)
