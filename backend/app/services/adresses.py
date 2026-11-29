"""Suggestions d'adresse pour la saisie.

Proxy de la Base Adresse Nationale (api-adresse.data.gouv.fr), service public
gratuit et sans clé. Le front passe par ce routeur et pas par un appel direct :
la politique de sécurité du navigateur n'autorise que l'API, et la
saisie du CGP ne part pas de son navigateur vers un tiers.

La saisie d'adresse n'est jamais bloquée par ce service : sa panne rend une
liste vide, le CGP tape l'adresse à la main comme avant.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

journal = logging.getLogger(__name__)

URL_BAN = "https://api-adresse.data.gouv.fr/search/"
LONGUEUR_MINIMALE = 3
LIMITE = 5
DELAI_SECONDES = 3


def suggerer(requete: str) -> list[dict[str, str]]:
    texte = (requete or "").strip()
    if len(texte) < LONGUEUR_MINIMALE:
        return []
    url = URL_BAN + "?" + urllib.parse.urlencode(
        {"q": texte[:200], "limit": LIMITE, "autocomplete": 1}
    )
    try:
        with urllib.request.urlopen(url, timeout=DELAI_SECONDES) as reponse:  # noqa: S310 (URL fixe, https)
            corps = json.load(reponse)
    except (OSError, ValueError) as exc:
        journal.warning("adresses: service indisponible (%s)", type(exc).__name__)
        return []
    resultat: list[dict[str, str]] = []
    for element in corps.get("features") or []:
        proprietes = element.get("properties") or {}
        resultat.append(
            {
                "libelle": str(proprietes.get("label") or ""),
                "adresse": str(proprietes.get("name") or ""),
                "code_postal": str(proprietes.get("postcode") or ""),
                "ville": str(proprietes.get("city") or ""),
            }
        )
    return resultat
