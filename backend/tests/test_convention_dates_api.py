"""Une seule convention de date en sortie d'API.

Chaque module de schemas serialise ses `datetime` ; une divergence
(`strftime` tronque les microsecondes, `isoformat` les garde) ferait servir
`created_at` avec ou sans microsecondes selon l'ecran.
"""

import pathlib
import re
from datetime import datetime, timezone

from app.schemas.dates import DatetimeZ, iso_z

SCHEMAS = pathlib.Path(__file__).resolve().parents[1] / "app" / "schemas"

# Les deux ecritures qui ont diverge. Aucune ne doit reparaitre hors du module
# qui les remplace.
ECRITURES_INTERDITES = (
    'strftime("%Y-%m-%dT%H:%M:%SZ")',
    'isoformat().replace("+00:00", "Z")',
)


def test_les_microsecondes_ne_se_perdent_pas():
    instant = datetime(2026, 8, 28, 14, 30, 5, 123456, tzinfo=timezone.utc)
    assert iso_z(instant) == "2026-08-28T14:30:05.123456Z"


def test_un_instant_sans_microseconde_reste_court():
    instant = datetime(2026, 8, 28, 14, 30, 5, tzinfo=timezone.utc)
    assert iso_z(instant) == "2026-08-28T14:30:05Z"


def test_le_suffixe_est_toujours_z_jamais_plus_zero_zero():
    instant = datetime(2026, 8, 28, 16, 30, 5, tzinfo=timezone.utc).astimezone()
    assert iso_z(instant).endswith("Z")
    assert "+00:00" not in iso_z(instant)


def test_un_instant_nul_traverse():
    assert iso_z(None) is None


def test_aucun_schema_ne_reecrit_la_convention():
    """La garde : un module qui reecrit la serialisation peut la reecrire
    autrement, et c'est exactement ce qui est arrive."""
    fautifs = []
    for fichier in sorted(SCHEMAS.glob("*.py")):
        if fichier.name == "dates.py":
            continue
        source = fichier.read_text(encoding="utf-8")
        for ecriture in ECRITURES_INTERDITES:
            if ecriture in source:
                fautifs.append(f"{fichier.name} : {ecriture}")
    assert fautifs == [], (
        "Ces schemas reecrivent la convention de date au lieu de lire "
        "`app/schemas/dates.py` : " + ", ".join(fautifs)
    )


def test_le_type_partage_serialise_bien():
    from pydantic import BaseModel

    class Modele(BaseModel):
        quand: DatetimeZ
        peut_etre: DatetimeZ | None = None

    modele = Modele(quand=datetime(2026, 8, 28, 9, 0, 0, 42, tzinfo=timezone.utc))
    rendu = modele.model_dump(mode="json")
    assert rendu["quand"] == "2026-08-28T09:00:00.000042Z"
    assert rendu["peut_etre"] is None


def test_aucun_module_ne_redefinit_le_type_partage():
    """`DatetimeZ` etait defini deux fois, chacun sur sa propre fonction."""
    redefinitions = [
        fichier.name
        for fichier in sorted(SCHEMAS.glob("*.py"))
        if fichier.name != "dates.py"
        and re.search(r"^DatetimeZ\s*=", fichier.read_text(encoding="utf-8"), re.M)
    ]
    assert redefinitions == []
