"""Formes canoniques d'un nom et d'une adresse, pour COMPARER deux écritures
de la même chose (socle de conformité des pièces).

Ces formes ne servent qu'à comparer : elles ne remplacent jamais la valeur
affichée sur la fiche ni celle lue sur la pièce. « M. et Mme LEFÈVRE » et
« lefevre » désignent le même foyer ; « 12 avenue Foch » et « 12 av. Foch »
la même adresse. Sans cette mise à plat, le contrôle de conformité sortirait
une alerte à chaque accent et le CGP cesserait de les lire.

Distinct de `normalisation_texte.py`, qui répare un mojibake d'encodage dans
les libellés de fonds : rien de commun, ni le domaine ni l'usage.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# Civilités et connecteurs de compte joint : présents ou non, ils ne disent
# rien de l'identité. « M. et Mme LEFEVRE » porte un seul token utile.
CIVILITES_CONNECTEURS: frozenset[str] = frozenset(
    {
        "m", "mr", "mme", "mlle", "monsieur", "madame", "mademoiselle",
        "et", "ou", "epoux", "epouse", "veuve", "ne", "nee",
    }
)

def sans_accents(texte: str | None) -> str:
    """Minuscules, sans diacritiques, espaces resserrés.

    Sert aussi bien à comparer deux valeurs qu'à chercher un libellé dans un
    document : une facture imprime « Électricité », le motif s'écrit
    « electricite ».
    """
    if not texte:
        return ""
    decompose = unicodedata.normalize("NFD", str(texte).lower())
    sans = "".join(c for c in decompose if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sans).strip()


def _base_comparaison(texte: str | None) -> str:
    """Sans accents, ponctuation ramenée à des espaces, espaces resserrés."""
    sans = sans_accents(texte)
    return " ".join(re.sub(r"[^\w\s]", " ", sans).split())


def normaliser_nom(nom: str | None) -> str:
    """Forme canonique d'un nom ou d'un prénom, pour comparaison."""
    return _base_comparaison(nom)


def tokens_nom(nom: str | None) -> set[str]:
    """Tokens signifiants d'un nom : ni civilités, ni connecteurs, ni initiales.

    Une initiale seule (« J. Mercier ») n'identifie personne : la retenir
    ferait recouper « Julien Mercier » et « Jean Mercier » sur le « j ».
    """
    return {
        t
        for t in normaliser_nom(nom).split()
        if len(t) > 1 and t not in CIVILITES_CONNECTEURS
    }


def memes_personnes(un: str | None, autre: str | None) -> bool:
    """Deux libellés de nom désignent-ils la même personne ?

    Règle volontairement LARGE : un token
    signifiant partagé suffit. Un nom d'usage marital, un prénom composé
    tronqué, un ordre inversé (« MERCIER Julien » contre « Julien Mercier »)
    ne doivent pas faire conclure à la pièce d'un tiers - ce verdict est
    bloquant, un faux positif renverrait un vrai client déposer une pièce
    qu'il a déjà. Le verdict d'avertissement `identite_divergente` ramasse
    les écarts plus fins.

    Rend False si l'un des deux côtés n'a aucun token : on ne conclut pas
    sur une identité inconnue.
    """
    tokens_un, tokens_autre = tokens_nom(un), tokens_nom(autre)
    if not tokens_un or not tokens_autre:
        return False
    return bool(tokens_un & tokens_autre)


# --- Le même nom, le même prénom --------------------------------------------
#
# Lus par le criblage (`criblage`), les doublons de personnes (`doublons`) et
# l'écart d'identité d'une pièce (`conformite_pieces`) : une seule règle pour
# dire que deux écritures désignent la même personne.

# Les mentions d'état civil abrégées qu'une pièce imprime entre deux noms
# (« GUILLOT EPSE DOUCET », « GUILLOT VVE DOUCET ») : des marqueurs, jamais des
# noms. Ajoutées aux civilités pour `meme_nom` SEULEMENT : `tokens_nom` garde
# sa table, celle du verdict bloquant `piece_tiers`, qu'on ne retouche pas.
_MENTIONS_ETAT_CIVIL: frozenset[str] = CIVILITES_CONNECTEURS | frozenset(
    {"ep", "epse", "epx", "vve", "veuf"}
)

# Les particules qui se soudent au mot suivant pour comparer deux noms.
_PARTICULES_SOUDEES: frozenset[str] = frozenset(
    {
        "le", "la", "les", "de", "da", "du", "des", "d", "l", "di", "del",
        "della", "dos", "das", "do", "st", "ste", "ben", "bin", "van", "von",
        "der", "den", "ter", "ten", "mac", "mc",
    }
)


# Mémoïsées, celle-ci et `cle_prenom` : les doublons d'un import de 500
# lignes comparent les noms deux à deux (`doublons.chercher_doublons`), 5 s
# mesurées sans cache.
@lru_cache(maxsize=8192)
def mots_soudes(nom: str | None) -> frozenset[str]:
    """Les mots d'un nom, chaque particule soudée au mot qui la suit
    (« SAINT PIERRE » -> « stpierre », « DE LA FONTAINE » -> « delafontaine »)."""
    mots = [
        {"saint": "st", "sainte": "ste"}.get(m, m)
        for m in normaliser_nom(nom).split()
        if m not in _MENTIONS_ETAT_CIVIL
    ]
    soudes: list[str] = []
    en_attente = ""
    for mot in mots:
        if mot in _PARTICULES_SOUDEES:
            en_attente += mot
            continue
        soudes.append(en_attente + mot)
        en_attente = ""
    if en_attente:
        soudes.append(en_attente)
    return frozenset(soudes)


def meme_nom(a: str | None, b: str | None) -> bool:
    """Deux écritures d'un nom désignent-elles le même nom de la même personne ?

    « DOUCET » et « GUILLOT EPSE DOUCET » sont le même nom, écrit avec et sans le
    nom de naissance ; « DUPONT » et « DUPONT DURAND » aussi (nom composé, ou
    deux noms dont une pièce n'imprime qu'un). Égaux quand les mots de l'un
    sont tous dans l'autre, une fois retirés casse, accents, ponctuation et
    mentions (« EPSE », « NEE », « VVE »). « MARTIN » et « MARTINEZ » restent
    deux noms : on compare des mots entiers.

    LA PARTICULE FAIT PARTIE DU NOM : « GALL » et « LE GALL », « SILVA » et
    « DA SILVA » sont deux noms, la particule se soude au mot qui la suit."""
    ta, tb = mots_soudes(a), mots_soudes(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    petit = ta if len(ta) <= len(tb) else tb
    grand = tb if petit is ta else ta
    return petit <= grand and any(len(t) >= 3 for t in petit)


@lru_cache(maxsize=8192)
def cle_prenom(prenoms: str | None) -> str:
    """Le prénom usuel (le texte avant toute virgule) sous sa forme de
    comparaison : accents, casse, ponctuation et trait d'union pliés en
    espaces. Vide si absent.

    raccourci: le prénom usuel n'est pas isolé par une table des têtes de
    composé (« Henri Edmond » rendrait « Henri », « Marie Claire » resterait
    entier). Ici, le texte entier avant la
    virgule : `prenoms_compatibles` compare par préfixe de mots, donc
    « Henri Edmond » reste compatible avec « Henri ». Plafond : « Henri
    Edmond » contre « Edmond » (second prénom d'usage) ne se reconnaissent
    pas. Upgrade : isoler le prénom usuel le jour où une fiche en souffre."""
    return normaliser_nom((prenoms or "").split(",")[0])


def prenoms_compatibles(a: str | None, b: str | None) -> bool:
    """Deux prénoms peuvent-ils désigner la même personne ? Oui quand l'un est
    le début, mot à mot, de l'autre : « Rose » ~ « Rose-Marie »,
    « Rose-Marie » ~ « Rose Marie », jamais « Marie » ~ « Rose-Marie ». Non si
    l'un manque."""
    mots_a, mots_b = cle_prenom(a).split(), cle_prenom(b).split()
    if not mots_a or not mots_b:
        return False
    court, long = sorted((mots_a, mots_b), key=len)
    return long[: len(court)] == court


# --- Les formes juridiques --------------------------------------------------

# Ce qui se RETIRE du nom d'une personne MORALE pour le rapprocher : « SCI
# ROUX » et « ROUX » désignent la même société, et une correspondance qui
# bute sur « SARL » manque la société gelée. Union large : les
# formes qui qualifient une société, « sa » (qui ne qualifie qu'en tête,
# mais se retire partout d'un nom déjà connu pour moral) et les mots de
# raison sociale, en minuscules sans accent.
FORMES_JURIDIQUES: frozenset[str] = frozenset(
    {
        "sas", "sasu", "sarl", "eurl", "snc", "sca", "scs", "sem", "spfpl",
        "sci", "scp", "scm", "scic", "scop", "scea", "scpi", "earl", "gaec",
        "gie", "sel", "selarl", "selas", "selafa", "selca",
        "societe", "association", "mutuelle", "fondation", "syndicat",
        "groupement", "holding", "copropriete", "etablissement",
        "ltd", "gmbh", "inc", "plc", "llc", "llp", "bv", "nv", "ag",
        "spa", "srl", "ooo", "jsc", "ao", "pao", "ojsc", "cjsc",
        "sa",
        "co", "company", "group", "groupe",
    }
)
