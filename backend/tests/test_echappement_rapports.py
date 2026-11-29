"""Un seul passage d'échappement par chaîne imprimée dans un document.

`blocs.section` et `blocs.paires` échappent eux-mêmes leurs arguments. Leur
passer un `escape(...)` échappe deux fois : le client lit
« Equilibre d&#x27;Antoine &amp; Cie » là où l'écran affiche
« Equilibre d'Antoine & Cie ». Le défaut est invisible en relecture de code
(les deux appels sont corrects pris séparément) et invisible au test unitaire
qui cherche une sous-chaîne, puisque le document contient bien le nom.

Deux tests : le cas nommé, et le balayage du dossier qui empêche le second
site d'apparaître.
"""

import ast
from pathlib import Path

from app.services.rapports import blocs

DOSSIER_RAPPORTS = Path(blocs.__file__).parent

# Les fonctions de `blocs` qui échappent elles-mêmes ce qu'on leur donne. Une
# fonction qui rejoint cette liste doit rejoindre le balayage avec elle.
QUI_ECHAPPENT = {
    # `titre` et `complement`, tous deux positionnels.
    "section": (0, 1),
    # `ventilation(parts, lignes_sri, titre, complement)` : les deux libellés.
    "ventilation": (2, 3),
}


def test_le_nom_de_l_allocation_n_est_echappe_qu_une_fois() -> None:
    """Le bandeau de la répartition proposée, tel que le client le lit."""
    rendu = blocs.section("Répartition proposée", "Equilibre d'Aubert & Cie")
    assert "Equilibre d&#x27;Aubert &amp; Cie" in rendu
    # Le double échappement se reconnaît à l'esperluette de l'entité elle-même.
    assert "&amp;amp;" not in rendu
    assert "&amp;#x27;" not in rendu


def _appels_doublement_echappes(source: str) -> list[str]:
    """Les appels du fichier qui passent un `escape(...)` à une fonction qui
    échappe déjà."""
    fautes = []
    for noeud in ast.walk(ast.parse(source)):
        if not isinstance(noeud, ast.Call):
            continue
        fonction = noeud.func
        nom = (
            fonction.attr
            if isinstance(fonction, ast.Attribute)
            else fonction.id
            if isinstance(fonction, ast.Name)
            else None
        )
        if nom not in QUI_ECHAPPENT:
            continue
        for rang in QUI_ECHAPPENT[nom]:
            if rang >= len(noeud.args):
                continue
            argument = noeud.args[rang]
            if (
                isinstance(argument, ast.Call)
                and isinstance(argument.func, ast.Name)
                and argument.func.id == "escape"
            ):
                fautes.append(f"{nom}(...) argument {rang}, ligne {noeud.lineno}")
    return fautes


def test_aucun_document_n_echappe_deux_fois() -> None:
    """Balayage du dossier `rapports/` : le défaut ne peut pas réapparaître
    ailleurs sans que ce test le nomme, fichier et ligne."""
    fautes = {
        fichier.name: trouvees
        for fichier in sorted(DOSSIER_RAPPORTS.glob("*.py"))
        if (trouvees := _appels_doublement_echappes(fichier.read_text()))
    }
    assert fautes == {}, f"échappement double : {fautes}"
