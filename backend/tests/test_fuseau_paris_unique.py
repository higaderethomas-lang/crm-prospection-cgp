"""Le fuseau de Paris se déclare une fois.

Il l'était huit fois dans `app/` (horloge, relances, rappels, agenda, quatre
crons) : une seule déclaration, `horloge.FUSEAU_PARIS`, et les autres
l'importent. Même doctrine que `test_garde_date_du_jour.py` pour
`date.today()`.
"""

import re
from pathlib import Path

import app

APP = Path(app.__file__).parent
MOTIF = re.compile(r"ZoneInfo\(\s*[\"']Europe/Paris[\"']\s*\)")


def test_le_fuseau_de_paris_n_est_declare_que_dans_l_horloge() -> None:
    declarations = sorted(
        str(chemin.relative_to(APP))
        for chemin in APP.rglob("*.py")
        if MOTIF.search(chemin.read_text())
    )
    assert declarations == ["services/horloge.py"]
