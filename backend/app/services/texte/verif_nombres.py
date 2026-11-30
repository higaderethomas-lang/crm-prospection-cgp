"""LE VERIF DES NOMBRES : tout nombre d'un texte rédigé par le modèle est un nombre du
dossier qu'on lui a servi, sinon le texte est écarté.

Les leçons qui l'ont façonné :

- six montants fabriqués sortis « prêts » sur un bilan ;
- la consigne interdisait les chiffres, le modèle les a écrits en lettres
  (« près de trois millions d'euros », « quarante-cinq pour cent ») : les lettres comptent ;
- « vous gérez des SCPI depuis plus de vingt ans » passait parce qu'une part de
  20 % figurait au dossier. UNE DURÉE SE VALIDE PAR UNE DURÉE (ans, années, mois, ordinaux
  compris), UN HORIZON PAR UN HORIZON.

L'ASSIETTE (`assiette_du_texte`) : les nombres du texte servi au modèle, en chiffres et en
lettres. Une durée du dossier : un nombre suivi d'une unité de durée, ou porté par une ligne
dont le libellé nomme une durée (« Horizon : 8 », « Âge : 52 ») ; un horizon : une durée
dite sous le mot « horizon » ou sur une ligne qui le nomme.

CE QUE LE VERIF NE FAIT PAS : il ne juge que les nombres. Un code ISIN et un caractère
encodé d'URL sont des références, jamais des valeurs. Le zéro d'une prose (« aucun ») n'est
pas un nombre lu.
"""

from __future__ import annotations

import re
import unicodedata

from app.services.texte.nombres_en_lettres import (
    DUREE,
    nombres_ecrits,
    nombres_ecrits_avec_unite,
)

#: Groupé par milliers seulement après une tête de un à trois chiffres :
#: « en 2015 300 000 » se lit 2015 puis 300 000, jamais 2 015 300 000.
_NOMBRE = re.compile(
    r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
)
#: Les fractions d'un seul caractère (« ½ », « ¾ ») : un entier qui les précède s'y ajoute.
_FRACTION_UNICODE = re.compile(r"(\d*)([¼-¾⅐-⅞])")
#: Un code ISIN (deux lettres, neuf caractères, une clé) : une référence.
_ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
#: Un caractère encodé d'une URL (« %20 ») : une référence, jamais « 20 ».
_ENCODAGE_URL = re.compile(r"%[0-9A-Fa-f]{2}")

_UNITE_DUREE = r"(?:ans?|ann[ée]es?|mois)\b"
_DUREE_EN_CHIFFRES = re.compile(
    r"(?<![\d,.])(\d+(?:[.,]\d+)?)(?:\s?(?:e|er|re|ère|ème|eme|è))?[\s  ]*"
    + _UNITE_DUREE,
    re.I,
)
#: Une fourchette de durées du dossier (« de 3 à 5 ans ») : la première borne en est une.
_FOURCHETTE_DE_DUREES = re.compile(
    r"(?<![\d,.])(\d+(?:[.,]\d+)?)[\s  ]*(?:à|a|-|et|ou)[\s  ]*"
    r"(?:(?:moins|plus)\s+de\s+)?\d+(?:[.,]\d+)?[\s  ]*" + _UNITE_DUREE,
    re.I,
)
_INDICE_D_HORIZON = re.compile(
    r"\bhorizons?\b|\bdur[ée]es?\s+(?:de\s+(?:placement|d[ée]tention)\s+)?"
    r"(?:conseill|recommand|propos)[ée]es?\b|\bdur[ée]es?\s+de\s+d[ée]tention\b",
    re.I,
)
_FENETRE_D_HORIZON = 60
_FIN_DE_PROPOSITION = re.compile(r"[.;!?\n]|,\s")
#: Le libellé d'une ligne du dossier qui nomme une durée : ses nombres en sont.
_LIBELLE_DE_DUREE = re.compile(r"horizon|dur[ée]e|[âa]ge\b|anciennet|depuis", re.I)


def _references_retirees(texte: str) -> str:
    return _ENCODAGE_URL.sub(" ", _ISIN.sub(" ", texte or ""))


def nombres_de_la_prose(texte: str) -> list[float]:
    """Les nombres d'une prose, en chiffres et en toutes lettres (avec leur unité,
    `nombres_en_lettres`), fractions comprises."""
    nombres: list[float] = []
    texte = _references_retirees(texte)
    for entier, fraction in _FRACTION_UNICODE.findall(texte):
        nombres.append(round(int(entier or 0) + unicodedata.numeric(fraction), 2))
    texte = _FRACTION_UNICODE.sub(" ", texte)
    for brut in _NOMBRE.findall(texte):
        nu = re.sub("[   ]", "", brut).replace(",", ".")
        nombres.append(round(float(nu), 2))
    nombres.extend(round(n, 2) for n in nombres_ecrits(texte))
    return nombres


def durees_de_la_prose(texte: str) -> list[float]:
    texte = _references_retirees(texte)
    durees = [
        round(float(m.group(1).replace(",", ".")), 2) for m in _DUREE_EN_CHIFFRES.finditer(texte)
    ]
    durees.extend(round(v, 2) for v, unite in nombres_ecrits_avec_unite(texte) if unite == DUREE)
    return durees


def horizons_de_la_prose(texte: str) -> list[float]:
    vus: list[float] = []
    texte = texte or ""
    for m in _INDICE_D_HORIZON.finditer(texte):
        suite = texte[m.end() : m.end() + _FENETRE_D_HORIZON]
        fin = _FIN_DE_PROPOSITION.search(suite)
        vus.extend(durees_de_la_prose(suite[: fin.start()] if fin else suite))
    return vus


class Assiette(set):
    """Les nombres qu'un texte peut citer (l'ensemble), et parmi eux les durées et les
    horizons qu'il peut dire comme tels."""

    def __init__(self, nombres=(), durees=(), horizons=()) -> None:
        super().__init__(nombres)
        self.durees: set[float] = set(durees)
        self.horizons: set[float] = set(horizons)


def assiette_du_texte(*textes: str) -> Assiette:
    """L'assiette des textes servis au modèle (dossier, consigne du conseiller, texte
    actuel) : le côté qui AUTORISE se lit large (fourchettes, libellés de durée)."""
    nombres: set[float] = set()
    durees: set[float] = set()
    horizons: set[float] = set()
    for texte in textes:
        for ligne in (texte or "").splitlines():
            nombres.update(nombres_de_la_prose(ligne))
            durees.update(durees_de_la_prose(ligne))
            durees.update(
                round(float(m.group(1).replace(",", ".")), 2)
                for m in _FOURCHETTE_DE_DUREES.finditer(ligne)
            )
            horizons.update(horizons_de_la_prose(ligne))
            libelle, deux_points, valeur = ligne.partition(":")
            if deux_points and _LIBELLE_DE_DUREE.search(libelle):
                portes = nombres_de_la_prose(valeur)
                durees.update(portes)
                if _INDICE_D_HORIZON.search(libelle) or re.search(r"horizon", libelle, re.I):
                    horizons.update(portes)
    # Un nombre du dossier se cite arrondi (« 33 % » pour 33,33) : l'arrondi
    # n'invente rien.
    nombres |= {round(n) for n in nombres} | {round(n, 1) for n in nombres}
    return Assiette(nombres, durees | horizons, horizons)


def orphelins(texte: str, assiette: Assiette) -> list[float]:
    """Les nombres de la prose sans source au dossier, triés, sans doublon."""
    hors = {n for n in nombres_de_la_prose(texte) if n not in assiette}
    hors.update(n for n in durees_de_la_prose(texte) if n not in assiette.durees)
    hors.update(n for n in horizons_de_la_prose(texte) if n not in assiette.horizons)
    return sorted(hors)


def _dit(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


def verifier_prose(texte: str, assiette: Assiette) -> str | None:
    """Le motif de rejet, ou None si la prose passe. Un seul nombre sans source écarte
    tout le texte : on ne discute pas avec un chiffre inventé."""
    hors = orphelins(texte, assiette)
    if not hors:
        return None
    quoi = "Nombres sans source" if len(hors) > 1 else "Nombre sans source"
    return f"{quoi} dans le dossier ({', '.join(_dit(n) for n in hors)}) : le texte proposé est écarté."
