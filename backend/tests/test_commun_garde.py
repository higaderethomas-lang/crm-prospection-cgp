"""Un actif, un revenu ou une charge détenu à deux se dit « Commun »,
partout ; « Foyer » comme détenteur n'apparaît pas. La clé
stockée reste `foyer`.

Garde de source : aucune chaîne « Foyer » seule dans le code du serveur (les
documents imprimés, le schéma de détention). Le mot reste permis dans une
phrase où il désigne le ménage (« Revenus nets du foyer »).
"""

import io
import tokenize
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def _chaines_foyer_seules() -> list[str]:
    trouvees: list[str] = []
    for fichier in sorted(APP.rglob("*.py")):
        # `__all__` des modèles : des noms de classes, pas des libellés.
        if fichier == APP / "models" / "__init__.py":
            continue
        source = fichier.read_text(encoding="utf-8")
        for jeton in tokenize.generate_tokens(io.StringIO(source).readline):
            if jeton.type == tokenize.STRING and jeton.string.strip("\"'") == "Foyer":
                trouvees.append(f"{fichier.relative_to(APP)}:{jeton.start[0]}")
    return trouvees


def test_aucun_libelle_foyer_seul_dans_le_serveur() -> None:
    assert _chaines_foyer_seules() == []
