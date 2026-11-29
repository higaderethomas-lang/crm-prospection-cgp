"""La garde de personne par identifiant n'a qu'une écriture.

`services/personnes.personne_du_perimetre` la porte. Aucun routeur ne doit
recopier en ligne la requête bornée puis le 404 « Personne introuvable. ».
Une copie qui dérive ouvre le dossier d'un autre cabinet : seul le
service lève encore ce 404.
"""

from pathlib import Path

import app

APP = Path(app.__file__).parent


def test_seul_le_service_leve_le_404_de_personne() -> None:
    copies = sorted(
        str(chemin.relative_to(APP))
        for chemin in APP.rglob("*.py")
        if 'introuvable("Personne introuvable.")' in chemin.read_text()
    )
    assert copies == ["services/personnes.py"]
