"""La forme des dates en sortie d'API (convention transverse).

**UNE seule écriture, pour toute l'API.** Recopiée dans chaque module de
schémas, elle divergeait : `strftime("%Y-%m-%dT%H:%M:%SZ")` tronque les
microsecondes, `isoformat()` les garde, et la même API servait
`created_at` avec ou sans microsecondes selon l'écran.

**C'est `isoformat()` qui l'emporte** : une troncature silencieuse
fait de deux instants distincts la même chaîne - deux écritures dans la
même seconde deviennent indiscernables dans un journal ou une piste
d'audit. La précision servie est celle que Postgres a rangée
(`timestamptz`, microseconde) ; un client qui n'en veut pas la coupe, un
client qui en a besoin ne peut pas l'inventer.

Les deux formes restent de l'ISO 8601 UTC suffixé `Z` : aucun consommateur
n'a à changer, `new Date()` et `datetime.fromisoformat` lisent les deux.
"""

from datetime import datetime, timezone
from typing import Annotated

from pydantic import PlainSerializer


def iso_z(valeur: datetime | None) -> str | None:
    """ISO 8601 UTC suffixé `Z`, jamais « +00:00 » : un suffixe divergent
    fausse la comparaison de chaînes côté front.

    `None` traverse : les schémas qui servent un instant nullable posent
    `when_used="unless-none"` ou passent par ici.
    """
    if valeur is None:
        return None
    return valeur.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


#: Le type à poser sur un champ `datetime` servi par l'API.
DatetimeZ = Annotated[
    datetime, PlainSerializer(iso_z, return_type=str, when_used="unless-none")
]
