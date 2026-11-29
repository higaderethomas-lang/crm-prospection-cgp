"""Stockage des photos de profil : jamais l'URL LinkedIn
brute, elle est signée et expire. Une copie est téléchargée à l'import et
servie par nous.

Stockage disque, bucket `photos` (`app/services/stockage_fichiers.py`) : le
front ne lit jamais le disque, tout passe par l'API. La clé d'une photo est
`{personne_id}`, sans extension : le content-type est posé à l'écriture et
relayé tel quel à la lecture.
"""

import uuid

from curl_cffi import requests
from curl_cffi.const import CurlOpt

from app.services import redirections_verifiees, securite_fichiers, stockage_fichiers

BUCKET = "photos"

EXTENSIONS_AUTORISEES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
TAILLE_MAX_OCTETS = 5 * 1024 * 1024
# Certains CDN (LinkedIn, Wikimedia...) rejettent le User-Agent par défaut
# d'un client HTTP en 403, qu'ils traitent comme un signal de robot.
EN_TETES = {"User-Agent": "Mozilla/5.0 (compatible; CrmProspectionBot/1.0)"}
# Plafond de sauts : `redirections_verifiees.MAX_REDIRECTIONS` (5).
# Échéance murale par photo, redirections et corps compris : l'import de
# leads est synchrone (`routers/leads.py`).
DELAI_TOTAL_SECONDES = 20.0


class ImageInvalide(Exception):
    """Content-Type absent de EXTENSIONS_AUTORISEES."""


def enregistrer_photo(personne_id: uuid.UUID, contenu: bytes, content_type: str) -> str:
    """Écrit la photo et renvoie l'URL servie par notre API. Écrase une photo
    existante de la même personne (même clé)."""
    if content_type not in EXTENSIONS_AUTORISEES:
        raise ImageInvalide(f"Content-Type non supporté : {content_type}")
    stockage_fichiers.televerser(BUCKET, str(personne_id), contenu, content_type)
    return f"/api/v1/personnes/{personne_id}/photo"


def telecharger_photo(personne_id: uuid.UUID) -> tuple[bytes, str] | None:
    """Contenu et content-type de la photo stockée, pour
    `GET /personnes/{id}/photo`. `None` si l'objet n'existe pas (le routeur
    en fait un 404)."""
    return stockage_fichiers.telecharger(BUCKET, str(personne_id))


def supprimer_photo(personne_id: uuid.UUID) -> None:
    """Retire la photo de la personne, à la suppression de sa fiche."""
    stockage_fichiers.supprimer(BUCKET, str(personne_id))


def _requeter_avec_redirections_verifiees(url: str) -> tuple[requests.Response, bytes] | None:
    """Garde SSRF : l'URL vient entièrement du fichier d'import, fourni
    par un utilisateur authentifié. Chaque saut passe par
    `redirections_verifiees.get_verifie` : adresses
    résolues toutes globales (`is_global`, liste blanche ; une liste
    noire laisserait passer 100.64.0.0/10), et l'IP validée imposée à curl
    (`CURLOPT_RESOLVE`), sans seconde résolution (rebinding). Plus de
    garde propre à ce module.

    Bornes tenues par curl : `MAXFILESIZE_LARGE` coupe le transfert au-delà
    de TAILLE_MAX_OCTETS, y compris sans `Content-Length` (curl >= 8.4) ;
    `accept_encoding=None` n'annonce ni ne décode aucune compression, sans
    quoi la borne porterait sur les octets compressés et une bombe gzip se
    décompresserait en RAM. `delai_total` : 20 s au plus par photo,
    redirections comprises. Renvoie (réponse, corps) ou None sur toute
    erreur réseau, cible refusée ou borne dépassée."""
    try:
        with requests.Session(headers=EN_TETES) as client:
            client.curl_options = {CurlOpt.MAXFILESIZE_LARGE: TAILLE_MAX_OCTETS}
            reponse = redirections_verifiees.get_verifie(
                client,
                url,
                timeout=DELAI_TOTAL_SECONDES,
                delai_total=DELAI_TOTAL_SECONDES,
                accept_encoding=None,
            )
            return reponse, reponse.content
    except requests.RequestsError:
        return None


# raccourci: téléchargement puis écriture séquentiels dans la requête
# d'import (un aller-retour réseau par photo), upgrade : traitement différé.
def telecharger_et_enregistrer(personne_id: uuid.UUID, url_source: str | None) -> str | None:
    """Best-effort : toute erreur (réseau, 404, type non image, trop lourd,
    URL non autorisée, panne disque) renvoie None plutôt que de lever.
    N'échoue jamais le lot entier à cause d'une photo indisponible."""
    if not url_source:
        return None
    resultat = _requeter_avec_redirections_verifiees(url_source)
    if resultat is None:
        return None
    reponse, contenu = resultat
    if reponse.status_code != 200:
        return None
    content_type = reponse.headers.get("content-type", "").split(";")[0].strip()
    # Le content-type vient du serveur distant : les octets doivent porter la
    # signature du type déclaré (un gzip ou du HTML servi en image/jpeg est
    # refusé ; fix round 1, M2).
    detecte = securite_fichiers.detecter_type_image_signature(contenu[:12])
    if detecte is None or detecte[0] != content_type:
        return None
    try:
        return enregistrer_photo(personne_id, contenu, content_type)
    except (ImageInvalide, OSError):
        return None
