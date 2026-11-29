"""Garde de l'horloge métier (`services/horloge.py`) : `date.today()` est
interdit dans le code produit : il rend la date du fuseau du serveur (UTC en
production), pas celle de Paris où vivent les CGP. Entre minuit
heure de Paris et minuit UTC (1 à 2 h selon la saison), « aujourd'hui » y est
encore hier.

Le défaut se répand vite : une CI lancée en soirée UTC suffit à faire
tomber des dizaines de tests. Ce test balaie tout `app/` plutôt qu'une liste
de sites connus, et ferme le trou pour la forme la plus commune de l'appel.

**Balayage AST, jamais texte.** `date.today()` apparaît AUSSI dans des
docstrings et commentaires qui EXPLIQUENT l'interdiction (`horloge.py`
par exemple ; `datetime.now(timezone.utc).date()`, une UTC délibérée, n'est
pas le défaut visé ici) : un grep sur la
chaîne s'y casserait le nez à chaque lecture. Deux formes réelles sont
détectées : `date.today()` (import `from datetime import date`) et
`datetime.date.today()` / `dt.date.today()` (chaîne `<module>.date.today()`,
import `import datetime`).

**raccourci** : un alias d'import (`from datetime
import date as d`) ou un appel via une variable réassignée (`today =
date.today` puis `today()`) échappent tous deux à ce garde : la résolution
d'alias exigerait de suivre les liaisons `ImportFrom`/`Assign` du module.
Plafond : ce garde protège contre la forme
directe, pas contre un détournement délibéré. Upgrade si l'une des deux formes
apparaît un jour : résoudre les alias d'`ImportFrom` avant de comparer.
"""

import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]  # backend/
PERIMETRE = RACINE / "app"

# AUCUNE exception : le `date_du_jour` des gabarits réglementaires lit
# l'heure de Paris, comme le reste.
# Une exception légitime s'ajoute ici avec son motif, jamais en silence.
EXCEPTIONS: set[Path] = set()


def _est_lecture_de_date_today(noeud: ast.AST) -> bool:
    """`date.today` (import `from datetime import date`) ou `<module>.date.
    today` (import `import datetime`, `X.date.today()`) : la valeur de
    l'attribut `today` compte, pas le nom qui la porte : voir le raccourci en
    tête de fichier pour ce qui échappe encore à cette détection."""
    if not (isinstance(noeud, ast.Attribute) and noeud.attr == "today"):
        return False
    porteur = noeud.value
    if isinstance(porteur, ast.Name):
        return porteur.id == "date"
    return isinstance(porteur, ast.Attribute) and porteur.attr == "date"


def _appelle_date_today(fichier: Path) -> bool:
    arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
    return any(
        isinstance(noeud, ast.Call) and _est_lecture_de_date_today(noeud.func)
        for noeud in ast.walk(arbre)
    )


def test_aucun_site_du_perimetre_n_appelle_date_today() -> None:
    fautifs = [
        str(fichier.relative_to(RACINE))
        for fichier in sorted(PERIMETRE.rglob("*.py"))
        if fichier not in EXCEPTIONS and _appelle_date_today(fichier)
    ]
    assert fautifs == [], (
        "date.today() interdit hors exception tracée (services/horloge.py) : " + ", ".join(fautifs)
    )


def test_chaque_exception_tracee_appelle_bien_date_today() -> None:
    """Une exception dont le fichier cesse d'appeler `date.today()` doit
    sortir de la liste : sinon elle protégerait un défaut qui n'existe plus,
    et un site fautif pourrait s'y glisser sans que le garde le voie."""
    assert all(_appelle_date_today(fichier) for fichier in EXCEPTIONS)
    assert not _appelle_date_today(RACINE / "app" / "services" / "reglementaire.py")


def _detecte(source: str) -> bool:
    arbre = ast.parse(source)
    return any(
        isinstance(noeud, ast.Call) and _est_lecture_de_date_today(noeud.func)
        for noeud in ast.walk(arbre)
    )


def test_detecte_date_today_import_direct() -> None:
    assert _detecte("from datetime import date\nx = date.today()\n") is True


def test_detecte_datetime_date_today_module_qualifie() -> None:
    """`import datetime` puis `datetime.date.today()` : la forme qui a un
    temps échappé à un grep (confondue avec
    `datetime.now(timezone.utc)`, une forme légitime)."""
    assert _detecte("import datetime\nx = datetime.date.today()\n") is True


def test_ne_detecte_pas_datetime_now_utc() -> None:
    """`datetime.now(timezone.utc).date()` est la forme UTC déliberée
    (`gamme_catalogue.py`) : jamais un faux positif."""
    assert (
        _detecte("from datetime import datetime, timezone\nx = datetime.now(timezone.utc).date()\n")
        is False
    )


def test_ne_detecte_pas_un_alias_d_import() -> None:
    """Raccourci documenté en tête de fichier : un alias échappe encore à ce
    garde. Ce test fixe le comportement actuel, pas un objectif - le faire
    rougir signale que la résolution d'alias a été ajoutée, pas une
    régression."""
    assert _detecte("from datetime import date as d\nx = d.today()\n") is False


def test_ne_detecte_pas_un_appel_via_variable_reassignee() -> None:
    """Même raccourci : `today = date.today` puis `today()` échappe encore."""
    assert _detecte("from datetime import date\ntoday = date.today\nx = today()\n") is False
