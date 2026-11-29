"""Ce qu'une saisie libre laisse RETENIR comme date de naissance, ou rien.

Point de vérité unique du produit, écran compris. Des copies divergent : une
borne du futur prise au jour **UTC** ferait passer pour future, entre minuit
et 2 h à Paris, une naissance du jour même ; une copie sans borne du futur
laisserait « 12/04/3000 » descendre sur `personne.date_naissance`, la colonne
que le criblage des gels et sanctions compare aux registres.

TOUS LES CANAUX ÉCRIVENT LA MÊME COLONNE. Plusieurs lectures pour une colonne,
c'est plusieurs vérités, et celle qui gagne dépend du canal.

CE QUE LE CRITÈRE DIT, et rien de plus : « 12/05/1986 » (le placeholder de
l'écran) ou « 1986-05-12 » (ce qu'un autre canal peut poser), un vrai jour du
calendrier, jamais à venir, jamais plus de 120 ans. Ce qu'il refuse n'est PAS une erreur de requête :
la fiche s'enregistre quand même et la colonne garde sa valeur. Une naissance
future est une faute de saisie, traitée comme illisible, jamais un 422 qui
bloquerait toute la fiche.

L'ÉCRAN S'APPUIE SUR LE MÊME (`frontend/src/lib/date-locale.ts`,
`dateNaissanceRetenue`) : sans quoi la mention sous le champ dirait une chose
et la colonne en ferait une autre, au premier format accepté d'un côté et pas
de l'autre.
"""

from datetime import date, datetime
from typing import Any

from app.services.horloge import aujourdhui_paris

# L'ordre compte : le français d'abord, c'est ce que le champ demande.
_FORMATS = ("%d/%m/%Y", "%Y-%m-%d")


def date_naissance_retenue(valeur: Any) -> date | None:
    """La date de naissance qu'on accepte d'écrire, ou None.

    `valeur` n'est pas typée `str` à dessein : elle vient parfois du JSON
    libre du bilan ou d'une lecture LLM, où `dateNaissance` peut arriver en
    nombre, en nul ou en objet. Rien de tout cela ne doit lever.
    """
    if not isinstance(valeur, str):
        return None
    texte = valeur.strip()
    if not texte:
        return None
    for format_ in _FORMATS:
        try:
            lue = datetime.strptime(texte, format_).date()
        except ValueError:
            continue
        return lue if _plausible(lue) else None
    return None


# PLUS DE 120 ANS : « 01/01/1880 » est signalé comme le futur et le 31/02.
# C'est une
# faute de frappe (1880 pour 1980), pas une naissance : traitée comme
# illisible, avec la même mention à l'écran (`dateNaissanceRetenue`).
AGE_MAXIMUM = 120


def _plausible(lue: date) -> bool:
    """Ni à venir, ni plus vieille que `AGE_MAXIMUM` ans au jour près (le 29
    février d'aujourd'hui borne au 28 février de l'année visée)."""
    jour = aujourdhui_paris()
    if lue > jour:
        return False
    annee = jour.year - AGE_MAXIMUM
    try:
        borne = jour.replace(year=annee)
    except ValueError:
        borne = date(annee, 2, 28)
    return lue >= borne
