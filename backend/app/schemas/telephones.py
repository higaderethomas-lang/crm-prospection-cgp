"""La forme d'un numéro de téléphone saisi À LA MAIN.

« abc » et « 12 » ne doivent pas entrer comme téléphone d'un lead, sans
quoi la liste afficherait « abc ». Même doctrine que l'adresse e-mail
(`adresses_mail.py`) : on n'exige pas une norme, on attrape la faute de
frappe. Un numéro s'écrit avec des chiffres, des espaces, `+ . - / ( )`, et
en compte au moins huit : le plus court des numéros réels, indicatif
compris. « 12 » n'en est pas un.

**Le vide reste le vide** : `None` et la chaîne blanche valent absence (un
lead peut n'avoir qu'un email), la joignabilité se garde ailleurs.

**L'import n'y passe PAS**, comme pour l'email : un fichier de 200 contacts
ne se refuse pas pour un numéro mal formé, il est enrichi ensuite.
"""

import re
from typing import Annotated

from pydantic import BeforeValidator

MOTIF_TELEPHONE = re.compile(r"^\+?[0-9 ().\-/]+$")
CHIFFRES_MIN = 8


def telephone_plausible(valeur: str | None) -> str | None:
    """Rogne, laisse passer le vide, refuse ce qui ne peut pas être composé."""
    if valeur is None:
        return None
    rogne = valeur.strip()
    if not rogne:
        return None
    if (
        not MOTIF_TELEPHONE.match(rogne)
        or len(re.sub(r"[^0-9]", "", rogne)) < CHIFFRES_MIN
    ):
        raise ValueError(
            "Ce numéro de téléphone n'est pas valide (exemple : 06 12 34 56 78)."
        )
    return rogne


Telephone = Annotated[str | None, BeforeValidator(telephone_plausible)]
