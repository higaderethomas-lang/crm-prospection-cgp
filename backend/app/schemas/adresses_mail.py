"""La forme d'une adresse e-mail en ENTRÉE d'API.

**UNE seule écriture, comme `schemas/dates.py` en sortie.** Déclaré
`str | None`, le champ `email` d'une personne laisserait `pas-un-email`
passer la création d'un lead, se ranger en base et s'afficher tel quel dans
la liste. Ce n'est pas un champ d'affichage : il
est le destinataire figé de TOUTE la file des mails automatiques, du
lien de dépôt et des relances. Une faute de frappe y devient un mail
qui ne partira jamais, sans que rien ne le dise à personne.

**Pourquoi pas `EmailStr` de Pydantic.** Il exige `email-validator`, une
dépendance de plus, et refuse des adresses que les serveurs acceptent. Ce
qu'on veut ici n'est pas la conformité RFC 5322 : c'est attraper la faute de
frappe (`jean.dupont`, `jean@`, `jean dupont@exemple.fr`). Le contrôle porte
donc sur la forme minimale d'une adresse routable : un nom, une arobase, un
domaine pointé.

**Le vide reste le vide.** `None` et la chaîne blanche traversent et valent
absence : un lead peut n'avoir qu'un téléphone, la garde de
joignabilité est ailleurs et ne se double pas ici.

**L'import de leads ne passe PAS par ce type**, délibérément : un
fichier de 200 contacts dont trois adresses sont fautives doit entrer avec
197 adresses et trois vides, pas être refusé en bloc. Le nettoyage vit dans
`routers/leads.py`, et les lignes nettoyées sont comptées dans le rapport
d'import.
"""

import re
from typing import Annotated

from pydantic import BeforeValidator

# Un nom, une arobase, un domaine pointé dont l'extension fait deux lettres au
# moins. Volontairement plus permissif que la RFC sur le nom (les `+`, points
# et tirets des alias passent) et plus strict sur le domaine, où vivent les
# fautes de frappe réelles.
MOTIF_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[A-Za-z]{2,}$")


def adresse_plausible(valeur: str | None) -> str | None:
    """Rogne, laisse passer le vide, refuse ce qui ne peut pas être routé."""
    if valeur is None:
        return None
    if not isinstance(valeur, str):
        # Un nombre ou un objet levait `AttributeError` sur `.strip()`, que
        # pydantic laisse filer en 500 : c'est un refus.
        raise ValueError("Une adresse e-mail est un texte.")
    rogne = valeur.strip()
    if not rogne:
        return None
    if not MOTIF_EMAIL.match(rogne):
        raise ValueError(
            "Cette adresse e-mail n'est pas valide (exemple : nom@domaine.fr)."
        )
    return rogne


AdresseMail = Annotated[str | None, BeforeValidator(adresse_plausible)]
