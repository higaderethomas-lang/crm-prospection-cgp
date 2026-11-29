"""Les pays à risque de la LCB-FT : trois listes officielles, datées et
sourcées. Ce module lit la base (`pays_a_risque.yaml`), réduite à ce que le
préremplissage du questionnaire demande.

Le questionnaire LCB-FT demandait au conseiller de juger de mémoire si un
pays figurait sur une liste du GAFI ou de l'Union (`lcbft.PAYS_LISTES`).
Ce module lit la base relue (`pays_a_risque.yaml`, relue après chaque
plénière du GAFI et chaque règlement délégué) et dit quel niveau de la
question un texte appelle : il PRÉREMPLIT, le conseiller confirme ou
corrige. Il ne devine rien : une forme ambiguë (« congolais », « coréen »)
n'est pas dans la base, un trou de reconnaissance ne fait aucune alerte.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

#: La liste noire du GAFI : contre-mesures.
APPEL_A_ACTION = "gafi_appel_a_action"


def _forme(texte: str) -> str:
    """« Côte d'Ivoire » -> « cote d ivoire » : sans accent, sans casse."""
    plat = unicodedata.normalize("NFKD", str(texte))
    plat = "".join(c for c in plat if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", plat))


@lru_cache(maxsize=1)
def base() -> dict:
    """La base relue. Lève `ValueError` si une liste cite un pays sans fiche :
    un pays qu'aucun texte ne reconnaîtrait."""
    brut = yaml.safe_load(
        (Path(__file__).parent / "pays_a_risque.yaml").read_text(encoding="utf-8")
    )
    pays = brut.get("pays") or {}
    for liste in brut.get("listes") or []:
        inconnus = [c for c in liste.get("pays") or [] if c not in pays]
        if inconnus:
            raise ValueError(f"pays_a_risque.yaml : {liste['cle']} cite {inconnus} sans fiche.")
    return brut


def relue_le() -> date:
    valeur = base()["relue_le"]
    return valeur if isinstance(valeur, date) else date.fromisoformat(str(valeur))


@lru_cache(maxsize=1)
def _motifs() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """(code, formes normalisées) de chaque pays listé."""
    b = base()
    codes = sorted({c for liste in b["listes"] for c in liste["pays"]})
    return tuple(
        (
            code,
            tuple(dict.fromkeys(
                _forme(f) for f in (b["pays"][code]["nom"], *(b["pays"][code].get("formes") or []))
            )),
        )
        for code in codes
    )


def pays_cites(texte: str | None) -> list[str]:
    """Les codes des pays à risque que ce texte nomme, mot entier : « russe »
    ne se lit pas dans « biélorusse », « Soudan du Sud » pas dans « Soudan »."""
    if not texte or not str(texte).strip():
        return []
    lu = f" {_forme(texte)} "
    return [code for code, formes in _motifs() if any(f and f" {f} " in lu for f in formes)]


def niveau_de_la_question(textes: list[str | None]) -> str | None:
    """La réponse que ces textes appellent à « Pays à haut risque »
    (`lcbft.PAYS_LISTES`) : `appel_action` sur la liste noire du GAFI,
    `surveillance_renforcee` sur la liste grise ou la liste de l'Union,
    None si aucun pays listé n'est nommé (jamais « aucun » : ne pas le
    reconnaître n'est pas l'avoir vérifié)."""
    codes = {code for texte in textes for code in pays_cites(texte)}
    if not codes:
        return None
    noire = next(liste for liste in base()["listes"] if liste["cle"] == APPEL_A_ACTION)
    return "appel_action" if codes & set(noire["pays"]) else "surveillance_renforcee"
