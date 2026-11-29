"""Une valeur rendue par le modèle doit être ÉCRITE dans le texte qu'il a lu.

Deux constats l'ont fondée : une fiche qui portait « revenus fonciers :
40 000 » sur l'avis d'un client sans revenu foncier (le modèle avait comblé
un champ que la règle laissait vide), et des DATES absentes du texte (un
justificatif daté de 32 ans, des naissances fausses de plusieurs décennies).

LA RÈGLE, une pour tous les schémas de pièce lus par le modèle :

- un MONTANT se retrouve dans le texte à la tolérance d'écriture près
  (espaces fines ou insécables, séparateur de milliers, virgule ou point
  décimal, centimes, signe, devise) ; sinon il est retiré, la case reste
  VIDE. Un champ que le schéma demande d'ADDITIONNER s'éprouve comme une
  somme de deux ou trois montants du texte ;
- un ZÉRO proposé par le modèle est refusé : c'est une affirmation (« aucun
  revenu foncier ») et presque tout texte porte un zéro quelque part ;
  raccourci: le zéro reste vide (un impôt net ou une TMI à zéro que la
  règle n'a pas lus se ressaisissent). Upgrade : redemander ce zéro au
  modèle avec sa citation si les cases vides pèsent aux conseillers ;
- un nombre d'UN OU DEUX chiffres n'est pas jugé : un « 2 » se lit partout
  (quantième, case, rang), l'ancrer ne prouverait rien ;
- une DATE au format AAAA-MM-JJ se lit dans le texte sous l'une de ses
  formes (JJ/MM/AAAA, mois en lettres, date tout en lettres d'un acte,
  AAMMJJ d'une bande MRZ, mois seul pour un premier ou dernier jour) ;
- tout le reste (noms, adresses, identifiants, libellés) n'est pas touché.

Pur : aucun modèle, aucun réseau. `mistral_ocr` l'applique à chaque lecture
du modèle et journalise les refus, sans la valeur.
"""

from __future__ import annotations

import calendar
import re
import types
import typing
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.services.lecture_pieces.communs import parser_montant, sans_accents

# Espaces que l'OCR sème dans les montants : insécable, fine, fine insécable.
_ESPACES = "   \t"
_GROUPE = re.compile(r"\d+")
# Écart toléré : le centime, ou le millionième relatif (aller-retour JSON).
_TOLERANCE = 0.011
_TOLERANCE_RELATIVE = 1e-6
# Borne de coût de l'épreuve d'un agrégat.
_PLAFOND_CANDIDATS_AGREGAT = 120
# En deçà, un nombre n'est pas jugé (un ou deux chiffres).
_PLUS_PETIT_JUGE = 100

# Champs dont le schéma DEMANDE une addition : le total n'est pas imprimé, il
# s'éprouve comme une somme du document (jamais dispensé). Clé : nom du schéma.
AGREGATS_TOLERES: dict[str, frozenset[str]] = {
    "ChampsAvis": frozenset({"pensions_retraites", "bic_bnc_ba"}),
}

# Les MONTANTS que les schémas de pièce déclarent en texte (`str | None`) :
# leur type ne les distingue pas d'un nom ou d'un identifiant, la liste le
# fait. Les taux du DIC n'y sont pas : un pourcentage n'est pas un montant
# (et « 0 % » de frais d'entrée y est une valeur courante).
MONTANTS_ECRITS_EN_TEXTE: dict[str, frozenset[str]] = {
    "ChampsBulletinSalaire": frozenset(
        {"net_imposable_cumul_annuel", "net_a_payer_du_mois", "salaire_brut_du_mois"}
    ),
    "ChampsTaxeFonciere": frozenset({"montant_total", "valeur_locative"}),
    "ChampsStatuts": frozenset({"capital_social"}),
    "ChampsLiasseTns": frozenset(
        {"chiffre_affaires", "resultat_net", "remuneration_dirigeant", "dividendes"}
    ),
}

# LE NUMÉRO D'UNE BOÎTE POSTALE N'EST PAS UN MONTANT :
# « B P 30413 » rendait acceptable 30 413 EUR de taxe foncière.
_BOITE_POSTALE = re.compile(
    r"\b(?:b\.?\s?p|cs|tsa|case postale|bo[iî]te postale)\.?\s*(?=\d)", re.IGNORECASE
)


@dataclass(frozen=True)
class Refus:
    """Un champ retiré : son chemin (« declarant_1.date_naissance ») et le
    motif. Jamais la valeur : elle est personnelle."""

    chemin: str
    motif: Literal["zero", "montant_absent", "date_absente"]


# --- Les nombres du texte -------------------------------------------------------


def nombres_du_texte(texte: str) -> list[float]:
    """Tous les nombres lisibles dans le texte, dans toutes leurs lectures
    plausibles : « 1.234 » vaut 1234 et 1.234, « 52 400 » vaut 52400 et
    porte aussi 52 et 400, « 498,500.00 » (milliers à l'anglaise) vaut
    498500. Refuser à tort coûte une donnée vraie : on garde tout."""
    t = texte or ""
    for esp in _ESPACES:
        t = t.replace(esp, " ")
    groupes = [(m.group(), m.start(), m.end()) for m in _GROUPE.finditer(t)]
    boites = {m.end() for m in _BOITE_POSTALE.finditer(t)}
    valeurs: set[float] = set()
    for i in range(len(groupes)):
        entier = groupes[i][0]
        # Un groupe à zéro devant (« ,00 », « 08/09 ») est un MORCEAU
        # d'écriture ; un groupe après une virgule est une partie décimale.
        if (len(entier) > 1 and entier[0] == "0") or (
            i > 0 and _separateur(t, groupes, i - 1) == ","
        ) or groupes[i][1] in boites:
            continue
        j = i
        while True:
            valeurs.add(float(entier))
            sep = _separateur(t, groupes, j)
            if sep in (",", "."):
                valeurs.add(float(f"{entier}.{groupes[j + 1][0]}"))
            if not (sep in (" ", ".", "'", ",") and len(groupes[j + 1][0]) == 3):
                break
            entier += groupes[j + 1][0]
            j += 1
    return sorted(valeurs)


def _separateur(texte: str, groupes: list[tuple[str, int, int]], j: int) -> str | None:
    if j + 1 >= len(groupes):
        return None
    return texte[groupes[j][2]: groupes[j + 1][1]]


def est_ancre(valeur: float, nombres: list[float]) -> bool:
    """La valeur se retrouve-t-elle dans les nombres du texte ? Au signe
    près, au centime près (« 40 128,45 » rendu 40128)."""
    v = abs(float(valeur))
    if _parmi(v, nombres):
        return True
    return v >= 1 and v == int(v) and any(abs(v - abs(n)) < 1.0 for n in nombres)


def _parmi(valeur: float, nombres: list[float]) -> bool:
    for n in nombres:
        ecart = abs(valeur - abs(n))
        if ecart <= _TOLERANCE or ecart <= _TOLERANCE_RELATIVE * max(1.0, abs(valeur)):
            return True
    return False


def _est_une_somme_du_document(valeur: float, nombres: list[float]) -> bool:
    """La valeur est-elle la somme de deux ou trois montants du texte ?"""
    v = abs(float(valeur))
    candidats = sorted({abs(n) for n in nombres if abs(n) >= 1.0}, reverse=True)[
        :_PLAFOND_CANDIDATS_AGREGAT
    ]
    for i, a in enumerate(candidats):
        if a >= v:
            continue
        for j in range(i + 1, len(candidats)):
            b = candidats[j]
            reste = v - a - b
            if abs(reste) <= _TOLERANCE:
                return True
            if reste > 0 and any(abs(reste - c) <= _TOLERANCE for c in candidats[j + 1:]):
                return True
    return False


# --- Les dates du texte ---------------------------------------------------------

_MOIS = ("janv", "fev", "mars", "avr", "mai", "juin", "juil", "aout", "sept", "oct", "nov", "dec")
_MOTS_DU_MOIS = {
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3, "avril": 4, "avr": 4,
    "mai": 5, "juin": 6, "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "sept": 9,
    "octobre": 10, "oct": 10, "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
}
_UNITES = {
    "zero": 0, "un": 1, "une": 1, "premier": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13,
    "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20, "vingts": 20, "trente": 30,
    "quarante": 40, "cinquante": 50, "soixante": 60,
}
_MOTS_DE_NOMBRE = frozenset({*_UNITES, "et", "cent", "cents", "mil", "mille"})


def _nombre_en_lettres(mots: list[str]) -> int | None:
    """« mil neuf cent quatre-vingt-sept » (en mots) -> 1987. « quatre » puis
    « vingt » font 80, pas 24 ; « soixante et onze » fait 71."""
    total, courant, precedent, vu = 0, 0, None, False
    for mot in mots:
        if mot == "et":
            continue
        if mot in ("cent", "cents"):
            courant = (courant or 1) * 100
        elif mot in ("mil", "mille"):
            total += (courant or 1) * 1000
            courant = 0
        elif mot in ("vingt", "vingts") and precedent == "quatre":
            courant += 80 - 4
        elif mot in _UNITES:
            courant += _UNITES[mot]
        else:
            return None
        precedent, vu = mot, True
    return total + courant if vu else None


def _dates_en_lettres(texte: str) -> set[date]:
    """Les dates d'un acte écrites tout en lettres : « le dix-huit juin mil
    neuf cent quatre-vingt-sept » (jour en lettres ou en chiffres, mois en
    toutes lettres, année en lettres ou en chiffres)."""
    mots = re.findall(r"[a-z0-9]+", sans_accents(texte or ""))
    trouvees: set[date] = set()
    for i, mot in enumerate(mots):
        mois = _MOTS_DU_MOIS.get(mot)
        if mois is None:
            continue
        j = i
        while j > 0 and mots[j - 1] in _MOTS_DE_NOMBRE and i - j < 4:
            j -= 1
        if j < i:
            jour = _nombre_en_lettres(mots[j:i])
        elif i > 0 and re.fullmatch(r"\d{1,2}(?:er)?", mots[i - 1]):
            jour = int(re.sub(r"\D", "", mots[i - 1]))
        else:
            continue
        k = i + 1
        while k < len(mots) and mots[k] in _MOTS_DE_NOMBRE and k - i < 9:
            k += 1
        if k > i + 1:
            annee = _nombre_en_lettres(mots[i + 1: k])
        elif i + 1 < len(mots) and re.fullmatch(r"\d{4}", mots[i + 1]):
            annee = int(mots[i + 1])
        else:
            continue
        if jour is None or annee is None or not (1800 <= annee <= 2100):
            continue
        try:
            trouvees.add(date(annee, mois, jour))
        except ValueError:
            continue
    return trouvees


def date_ecrite(iso: str | None, texte: str) -> bool:
    """La date ISO se lit-elle dans le texte sous l'une des formes d'une
    pièce ? « 18/10/2021 », « 18.10.2021 », « 18/10/21 », « 2021-10-18 »,
    « 211018 » (bande MRZ), « 18 octobre 2021 », « 1er oct. 2021 », la date
    tout en lettres d'un acte ; un premier ou dernier jour du mois se lit
    aussi sur son mois seul (« octobre 2021 »), un 1er janvier ou un 31
    décembre sur son année seule (« exercice 2021 »)."""
    try:
        jour = date.fromisoformat((iso or "")[:10])
    except ValueError:
        return True  # pas une date du calendrier : pas de notre ressort
    brut = texte or ""
    compact = re.sub(r"[\s./\-|]", "", brut)
    jj, mm, aaaa = f"{jour.day:02d}", f"{jour.month:02d}", f"{jour.year:04d}"
    formes = (jj + mm + aaaa, aaaa + mm + jj, aaaa[2:] + mm + jj, jj + mm + aaaa[2:])
    if any(forme in compact for forme in formes):
        return True
    nu = sans_accents(brut)
    mois = _MOIS[jour.month - 1]
    if re.search(rf"(?<!\d)0?{jour.day}\s*(?:er)?\s*[/.\-]?\s*{mois}\w*\.?\s*[/.\-]?\s*{aaaa}(?!\d)", nu):
        return True
    if re.search(rf"(?<!\d)0?{jour.day}[/.\- ]0?{jour.month}[/.\- ]{aaaa}(?!\d)", nu):
        return True
    if jour in _dates_en_lettres(brut):
        return True
    dernier = calendar.monthrange(jour.year, jour.month)[1]
    if jour.day in (1, dernier) and (
        re.search(rf"\b{mois}\w*\.?\s+{aaaa}(?!\d)", nu)
        or re.search(rf"(?<![\d/.])0?{jour.month}\s*[/.\-]\s*{aaaa}(?!\d)", nu)
    ):
        return True
    return (jour.month, jour.day) in ((1, 1), (12, 31)) and bool(
        re.search(rf"(?<![\d/.,]){aaaa}(?![\d/.,])", nu)
    )


_ISO = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ][\d:.+Z-]*)?")


# --- La règle, sur la réponse du modèle -----------------------------------------


def _champs_numeriques(schema) -> frozenset[str]:
    """Les champs int ou float du schéma et de ses sous-modèles."""
    noms: set[str] = set()
    vus: set[type] = set()

    def parcourir(modele) -> None:
        if modele in vus or not hasattr(modele, "model_fields"):
            return
        vus.add(modele)
        for nom, champ in modele.model_fields.items():
            pile = [champ.annotation]
            while pile:
                t = pile.pop()
                if t in (int, float):
                    noms.add(nom)
                elif hasattr(t, "model_fields"):
                    parcourir(t)
                elif typing.get_origin(t) in (typing.Union, types.UnionType, list):
                    pile.extend(a for a in typing.get_args(t) if a is not type(None))

    if schema is not None:
        parcourir(schema)
    return frozenset(noms)


def ancrer_au_texte(donnees, texte: str, schema) -> tuple[object, list[Refus]]:
    """(la réponse du modèle sans ce que le texte ne porte pas, les refus).

    Travaille sur la réponse BRUTE (dict JSON), à toute profondeur. Un champ
    refusé vaut None (la case reste vide), jamais une autre valeur.
    """
    nom = getattr(schema, "__name__", "")
    montants = _champs_numeriques(schema) | MONTANTS_ECRITS_EN_TEXTE.get(nom, frozenset())
    agreges = AGREGATS_TOLERES.get(nom, frozenset())
    nombres = nombres_du_texte(texte)
    refus: list[Refus] = []

    def juger_montant(valeur: float, cle: str) -> str | None:
        if valeur == 0:
            return "zero"
        if abs(valeur) < _PLUS_PETIT_JUGE:
            return None
        if est_ancre(valeur, nombres):
            return None
        if cle in agreges and _est_une_somme_du_document(valeur, nombres):
            return None
        return "montant_absent"

    def motif_de(valeur, cle: str) -> str | None:
        if isinstance(valeur, bool):
            return None
        if isinstance(valeur, (int, float)):
            return juger_montant(float(valeur), cle)
        if isinstance(valeur, str):
            if cle in montants:
                lu = parser_montant(valeur)
                if lu is not None:
                    return juger_montant(lu, cle)
            if _ISO.fullmatch(valeur.strip()) and not date_ecrite(valeur.strip(), texte):
                return "date_absente"
        return None

    def parcourir(valeur, chemin: str):
        if isinstance(valeur, dict):
            garde = {}
            for cle, sous in valeur.items():
                ici = f"{chemin}.{cle}" if chemin else str(cle)
                motif = motif_de(sous, str(cle))
                if motif:
                    refus.append(Refus(ici, motif))
                    garde[cle] = None
                else:
                    garde[cle] = parcourir(sous, ici)
            return garde
        if isinstance(valeur, list):
            garde = []
            for rang, element in enumerate(valeur):
                ici = f"{chemin}[{rang}]"
                motif = motif_de(element, chemin.rsplit(".", 1)[-1])
                if motif:
                    refus.append(Refus(ici, motif))
                    continue
                garde.append(parcourir(element, ici))
            return garde
        return valeur

    return parcourir(donnees, ""), refus
