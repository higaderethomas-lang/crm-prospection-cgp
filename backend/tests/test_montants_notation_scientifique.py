"""La lecture des montants saisis (`services/montants`)."""

import pytest


# ── La notation scientifique vaut zéro, comme à l'écran ─────────


@pytest.mark.parametrize("saisi", ["1e5", "2E3", "1,5e3", "Infinity", "inf", "-inf", "nan", "NaN"])
def test_depuis_saisie_refuse_la_notation_scientifique_comme_l_ecran(saisi: str) -> None:
    """Jumeau de `montantEnNombre` (`lib/formats.ts`) : l'écran lit
    « 1e5 » comme 0 ; le serveur le lisait 100 000 et
    le bilan imprimé disait un autre patrimoine que la fiche."""
    from app.services.montants import depuis_saisie

    assert depuis_saisie(saisi) == 0.0


def test_depuis_saisie_garde_un_nombre_fini() -> None:
    from app.services.montants import depuis_saisie

    assert depuis_saisie(float("inf")) == 0.0
    assert depuis_saisie(float("nan")) == 0.0
    assert depuis_saisie("100 000") == 100000.0
