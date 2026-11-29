"""La lecture d'une sortie JSON du modèle, avec les réparations sans risque.

Quatre réparations (`_sans_virgules_pendantes`, `_sans_texte_autour`,
`_valeurs_non_json_reprises`, `_echappements_repris`), plus `forme_de_l_erreur`
(défauts observés en production : une virgule pendante, un
« Voici le résultat : » devant l'objet, un `None` Python ou un `\\_` recopié de
l'OCR coûtaient une seconde demande, ou la pièce). Aucune réparation ne devine
une valeur : ce qui reste illisible se redemande (`mistral_ocr._json_ou_seconde_demande`).

Fonctions pures : appelées par la seconde demande de `mistral_ocr` (donc par la
fabrique) et par les étages qui relisent la sortie de la fabrique.
"""

from __future__ import annotations

import json
import logging
import re

journal = logging.getLogger(__name__)


def _sans_virgules_pendantes(brut: str) -> str:
    """Le texte sans clôture Markdown en tête ni virgule avant `}` ou `]`, hors chaînes.
    Retirer une virgule finale ne change aucune valeur."""
    texte = brut.strip()
    if texte.startswith("```"):
        texte = texte.split("\n", 1)[1] if "\n" in texte else ""
        if texte.rstrip().endswith("```"):
            texte = texte.rstrip()[:-3]
    sortie: list[str] = []
    dans_chaine = echappe = False
    for i, car in enumerate(texte):
        if dans_chaine:
            sortie.append(car)
            if echappe:
                echappe = False
            elif car == "\\":
                echappe = True
            elif car == '"':
                dans_chaine = False
            continue
        if car == '"':
            dans_chaine = True
        elif car == ",":
            suite = texte[i + 1:].lstrip()
            if suite[:1] in ("}", "]"):
                continue
        sortie.append(car)
    return "".join(sortie)


def _sans_texte_autour(brut: str) -> str:
    """Le JSON seul : du PREMIER `{` ou `[` au DERNIER `}` ou `]` qui lui correspond.
    Sans accolade, le texte tel quel."""
    premiere = next((i for i, car in enumerate(brut) if car in "{["), None)
    if premiere is None:
        return brut
    fermante = "}" if brut[premiere] == "{" else "]"
    derniere = brut.rfind(fermante)
    if derniere <= premiere:
        return brut
    return brut[premiere:derniere + 1]


# Hors des chaînes seulement : un littéral Python devient son équivalent JSON, une valeur
# vide (`"x": ,`) devient `null`, un nombre `+12` ou `.5` garde ses chiffres. Aucun chiffre
# n'est créé.
_JETON_PYTHON = {"None": "null", "True": "true", "False": "false"}
_HORS_CHAINE = re.compile(
    r'(?P<chaine>"(?:[^"\\]|\\.)*")'
    r"|(?P<vide>(?<=:)\s*(?=[,}\]]))"
    r"|(?P<signe>(?<=[:\[,])(\s*)\+(?=\d))"
    r"|(?P<point>(?<=[:\[,])(\s*)-?\.(?=\d))"
    r"|(?P<mot>\b(?:None|True|False)\b)"
)


def _valeurs_non_json_reprises(brut: str) -> str:
    def remplacer(m: re.Match) -> str:
        if m.group("chaine") is not None:
            return m.group("chaine")
        if m.group("vide") is not None:
            return " null"
        if m.group("signe") is not None:
            return m.group("signe")[:-1]
        if m.group("point") is not None:
            return m.group("point").replace(".", "0.")
        return _JETON_PYTHON[m.group("mot")]

    return _HORS_CHAINE.sub(remplacer, brut or "")


# Les échappements du markdown de l'OCR (`\_`, `\*`, `\|`, `\#`) recopiés dans une chaîne :
# une barre suivie d'autre chose qu'un échappement JSON est une barre littérale, doublée.
# `fermer` (dernier essai) : une barre en fin de chaîne qui avale le guillemet fermant se
# ferme, quand ce qui suit ne peut que clore la valeur. Aucune valeur ne change.
_ECHAPPEMENTS_JSON = set('"\\/bfnrtu')


def _echappements_repris(brut: str, *, fermer: bool = False) -> str:
    sortie: list[str] = []
    dans_chaine = False
    i, n = 0, len(brut or "")
    while i < n:
        car = brut[i]
        if not dans_chaine:
            dans_chaine = car == '"'
            sortie.append(car)
            i += 1
            continue
        if car == "\\":
            suivant = brut[i + 1] if i + 1 < n else ""
            if fermer and suivant == '"':
                apres = brut[i + 2:].lstrip(" \t")
                if apres[:1] in (",", "}", "]", "\n", ""):
                    sortie.append('\\\\"')
                    dans_chaine = False
                    i += 2
                    continue
            if suivant and suivant in _ECHAPPEMENTS_JSON:
                sortie.append(car + suivant)
                i += 2
                continue
            sortie.append("\\\\")
            i += 1
            continue
        if car == '"':
            dans_chaine = False
        sortie.append(car)
        i += 1
    return "".join(sortie)


def forme_de_l_erreur(brut: str, pos: int) -> str:
    """Les 24 caractères autour d'une erreur de lecture, lettres et chiffres masqués : la
    forme fautive (ponctuation, littéral) se journalise, jamais la donnée du client."""
    extrait = (brut or "")[max(0, pos - 12): pos + 12]
    return re.sub(r"[0-9]", "9", re.sub(r"[^\W\d_]", "x", extrait)).replace("\n", "⏎")


def lire_json(brut: str | None):
    """`json.loads`, puis les réparations sans risque, dans l'ordre ; `strict=False`
    (un saut de ligne brut dans une citation de l'OCR est un caractère). Lève l'erreur
    d'ORIGINE si aucune ne suffit : son motif et sa ligne sont ceux que la seconde demande
    montre au modèle."""
    if not isinstance(brut, str):
        raise json.JSONDecodeError("sortie vide", "", 0)
    try:
        return json.loads(brut)
    except json.JSONDecodeError as erreur:
        texte = brut
        complet = _sans_virgules_pendantes(_valeurs_non_json_reprises(_sans_texte_autour(texte)))
        for repare in (
            texte,  # un saut de ligne brut dans une chaîne, seul défaut (`strict=False`)
            _sans_virgules_pendantes(texte),
            _sans_texte_autour(texte),
            _sans_virgules_pendantes(_sans_texte_autour(texte)),
            complet,
            _echappements_repris(complet),
            _echappements_repris(complet, fermer=True),
        ):
            try:
                donnees = json.loads(repare, strict=False)
            except json.JSONDecodeError:
                continue
            journal.info("sortie JSON du modèle réparée sans appel")
            return donnees
        raise erreur from None


def deballer(donnees: object, cles: set[str]) -> object:
    """L'objet plat quand le modèle a recopié le schéma autour des valeurs (cas observé :
    `{"properties": {<vraies valeurs>}, "title": ..., "type": "object"}`) ou l'a
    enveloppé sous une seule clé (`{"LuRcPro": {...}}` se validerait en une instance
    entièrement vide). `cles` : les champs attendus ; sinon `donnees` inchangé. Seule
    écriture, pour l'extraction de `mistral_ocr` et pour la fabrique."""
    if not isinstance(donnees, dict) or cles & donnees.keys():
        return donnees
    interne = donnees.get("properties")
    if isinstance(interne, dict) and cles & interne.keys():
        return interne
    if len(donnees) == 1:
        (seule,) = donnees.values()
        if isinstance(seule, dict) and cles & seule.keys():
            return seule
    return donnees
