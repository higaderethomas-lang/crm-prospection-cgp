"""Le document tel qu'on le LIT, pour les assertions de texte.

Un document soigné est plein de caractères que personne ne tape : l'espace
insécable qui tient un nombre à son « % », celle qui empêche un « : » d'ouvrir
une ligne (`formats.lier_ponctuation`), l'apostrophe échappée en `&#x27;`. Une
assertion qui les épelle vérifie l'échappement et la typographie ; ce qu'elle
voulait vérifier, c'est la phrase.

D'où cette fonction, et la règle qu'elle porte : **une assertion sur du TEXTE
passe par `lisible`, une assertion sur la TYPOGRAPHIE s'en passe** et écrit le
caractère attendu. Les deux ont leur place - `test_charte_documents` mesure la
seconde sur les quatorze documents à la fois.

La liaison de la ponctuation en fait l'affaire de tous les documents, pas
d'un seul : d'où un module à part.
"""


def lisible(html: str) -> str:
    """Le HTML sans ses insécables ni ses entités d'échappement."""
    return (
        html.replace(" ", " ")
        .replace("\xa0", " ")
        .replace("&#x27;", "'")
        .replace("&quot;", '"')
        .replace("&amp;", "&")
    )
