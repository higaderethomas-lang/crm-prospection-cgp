"""Une seule définition du texte requis.

Dix `TexteNonVide` cohabitaient dans `app/schemas/`, chacun avec sa règle :
rogné ou non, octet nul refusé ou non. Une porte laissait passer l'octet
nul (interactions de lead), le sujet d'un mail pouvait n'être que
des espaces. La règle vit dans `schemas/texte.py`, les modules l'importent.
"""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas import cabinet, leads, mails, texte

SCHEMAS = Path(texte.__file__).parent


def test_aucun_module_ne_redefinit_le_texte_requis() -> None:
    redefinitions = [
        chemin.name
        for chemin in SCHEMAS.glob("*.py")
        if chemin.name != "texte.py"
        and re.search(r"^TexteNonVide\w* = ", chemin.read_text(), re.MULTILINE)
    ]
    assert redefinitions == []


@pytest.mark.parametrize(
    ("modele", "corps", "champ"),
    [
        (
            mails.DemandeEnvoiMail,
            {"destinataire": "serge.clement@exemple.fr", "sujet": "   ", "corps": "Bonjour"},
            "sujet",
        ),
        (leads.InteractionCreation, {"texte": "Rappel\x00"}, "texte"),
    ],
)
def test_le_texte_requis_suit_la_meme_regle_partout(modele, corps, champ) -> None:
    with pytest.raises(ValidationError) as erreur:
        modele.model_validate(corps)
    assert champ in {str(e["loc"][0]) for e in erreur.value.errors()}


def test_le_texte_requis_est_rogne() -> None:
    demande = mails.DemandeEnvoiMail.model_validate(
        {"destinataire": "serge.clement@exemple.fr", "sujet": "  Rendez-vous ", "corps": "x"}
    )
    assert demande.sujet == "Rendez-vous"


def test_un_nom_d_organisation_refuse_l_octet_nul() -> None:
    with pytest.raises(ValidationError) as erreur:
        cabinet.CabinetPatch.model_validate({"nom": "Exemple\x00"})
    assert [e["loc"] for e in erreur.value.errors()] == [("nom",)]
