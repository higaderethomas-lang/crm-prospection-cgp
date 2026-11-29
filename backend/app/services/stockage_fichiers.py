"""Stockage des fichiers sur disque : `STOCKAGE_DOSSIER/<bucket>/<cle>`.

Même interface que l'ancien client de stockage objet (`televerser`,
`telecharger`, `supprimer`, `creer_bucket_si_absent`) : un « bucket » est un
sous-dossier, une clé un chemin relatif sous ce dossier (`a/b.pdf` est permis).

Le type MIME de chaque objet est rangé à côté de lui (`<cle>.type`), pour
rendre au téléchargement celui qui a été déclaré au dépôt.

Garde : bucket et clé ne sortent jamais de la racine. Un `..`, un chemin
absolu ou un octet nul sont refusés (`CheminRefuse`), avant tout accès disque.
"""

import os
import tempfile
from pathlib import Path

from app.config import reglages

SUFFIXE_TYPE = ".type"
TYPE_PAR_DEFAUT = "application/octet-stream"


class CheminRefuse(ValueError):
    """Bucket ou clé qui sortirait de la racine du stockage."""


def racine() -> Path:
    return Path(reglages.stockage_dossier).resolve()


def _segment_sur(valeur: str, quoi: str) -> None:
    if not valeur or "\x00" in valeur:
        raise CheminRefuse(f"{quoi} vide ou invalide.")
    if valeur.startswith(("/", "\\")) or os.path.isabs(valeur):
        raise CheminRefuse(f"{quoi} absolu refusé : {valeur!r}.")
    parties = valeur.replace("\\", "/").split("/")
    if any(partie in ("", ".", "..") for partie in parties):
        raise CheminRefuse(f"{quoi} refusé : {valeur!r}.")


def _dossier_bucket(bucket: str) -> Path:
    _segment_sur(bucket, "Bucket")
    if "/" in bucket or "\\" in bucket:
        raise CheminRefuse(f"Bucket refusé : {bucket!r}.")
    return racine() / bucket


def chemin_objet(bucket: str, cle: str) -> Path:
    """Chemin disque de l'objet, garanti sous `racine()/bucket`."""
    dossier = _dossier_bucket(bucket)
    _segment_sur(cle, "Clé")
    if cle.endswith(SUFFIXE_TYPE):
        raise CheminRefuse(f"Clé réservée : {cle!r}.")
    chemin = (dossier / cle).resolve()
    if not chemin.is_relative_to(dossier.resolve()):
        raise CheminRefuse(f"Clé hors du bucket : {cle!r}.")
    return chemin


def creer_bucket_si_absent(bucket: str) -> None:
    """Idempotent."""
    _dossier_bucket(bucket).mkdir(parents=True, exist_ok=True)


def televerser(bucket: str, cle: str, contenu: bytes, content_type: str) -> None:
    """Écrit l'objet (écrase celui de même clé). Écriture atomique : un
    fichier temporaire du même dossier, puis renommage."""
    chemin = chemin_objet(bucket, cle)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    descripteur, temporaire = tempfile.mkstemp(dir=chemin.parent, prefix=".tmp-")
    try:
        with os.fdopen(descripteur, "wb") as fichier:
            fichier.write(contenu)
        os.replace(temporaire, chemin)
    except BaseException:
        Path(temporaire).unlink(missing_ok=True)
        raise
    Path(str(chemin) + SUFFIXE_TYPE).write_text(content_type or TYPE_PAR_DEFAUT)


def telecharger(bucket: str, cle: str) -> tuple[bytes, str] | None:
    """Contenu et type de l'objet, `None` s'il n'existe pas."""
    chemin = chemin_objet(bucket, cle)
    if not chemin.is_file():
        return None
    fichier_type = Path(str(chemin) + SUFFIXE_TYPE)
    content_type = (
        fichier_type.read_text().strip() if fichier_type.is_file() else TYPE_PAR_DEFAUT
    )
    return chemin.read_bytes(), content_type or TYPE_PAR_DEFAUT


def supprimer(bucket: str, cle: str) -> None:
    """Idempotent : un objet déjà absent n'est pas une erreur."""
    chemin = chemin_objet(bucket, cle)
    chemin.unlink(missing_ok=True)
    Path(str(chemin) + SUFFIXE_TYPE).unlink(missing_ok=True)
