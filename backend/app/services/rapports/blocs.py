"""Les blocs que les documents partagent (titres de section, paires
intitulé et valeur).

Les fonctions y sont publiques : un module frère qui importerait un `_nom` d'un
autre module aurait dit, par sa seule syntaxe, que la frontière est mal posée.
"""

from collections.abc import Callable
from html import escape



def section(titre: str, complement: str = "") -> str:
    droite = (
        f"<span class='section-complement'>{escape(complement)}</span>"
        if complement
        else ""
    )
    return f"<h2 class='section'>{escape(titre)}{droite}</h2>"


def paires(
    lignes: list[tuple[str, str]] | list[tuple[str, str, str]],
    echapper: Callable[[str], str] = escape,
) -> str:
    """Deux colonnes, l'intitulé à gauche et la valeur à droite.

    `echapper` : `escape` par défaut, qui échappe AUSSI les guillemets et
    rend donc « d&#x27;épargne ». C'est le comportement historique et deux
    documents l'attestent dans leurs tests ; on ne le change pas sous eux.
    Le bilan patrimonial passe `_texte` (quote=False) : ses intitulés sont
    pleins d'apostrophes, et un document qu'on ne peut plus chercher dans son
    propre HTML se relit mal. Un seul rendu de tableau, deux doctrines
    d'échappement assumées.

    **Un triplet pose une classe sur la ligne**. Le tableau des
    charges du bilan marque ainsi son total et sa charge d'emprunt ; il
    recopiait pour cela cette fonction entière, à une classe près. Une paire
    reste une paire : le troisième élément est facultatif.

    **La valeur vit dans un `span`** : la charte le pose en `inline-block`
    ferré à gauche, pour
    qu'une valeur longue se replie en un seul pavé au lieu d'un drapeau ferré
    à droite (`charte.py`, `.paires td.valeur > span`).
    """
    def _ligne(entree: tuple) -> str:
        cle, valeur = entree[0], entree[1]
        classe = f" class='{entree[2]}'" if len(entree) > 2 and entree[2] else ""
        return (
            f"<tr{classe}><td>{echapper(cle)}</td>"
            f"<td class='valeur'><span>{valeur}</span></td></tr>"
        )

    corps = "".join(_ligne(entree) for entree in lignes)
    return f"<table class='paires'>{corps}</table>"


