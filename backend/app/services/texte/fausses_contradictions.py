"""CE QUI N'EST PAS UNE CONTRADICTION : la même valeur écrite autrement.

Origine : sur un dossier réel, cinq badges « Dit au rendez-vous », aucun ne disait un vrai
désaccord, et le conseiller cesse de lire les vrais. Doctrine produit : « il faut juste
indiquer quand il y a un conflit, deux valeurs qui se contredisent. S'il n'y a pas de
conflit, on prend la valeur. »

SOUS-ENSEMBLE PUR, sans référentiels externes (pcs2020, table des nationalités du
KYC, table des établissements) :

- `sans_valeur` : « Non précisé », « Inconnu », « N/A » ne sont pas des valeurs ;
- `montants_proches` : à l'oral un montant s'arrondit ; sous 10 % de la valeur écrite
  (tolérance tranchée par le produit), la valeur écrite reste ;
- `telephones_equivalents` : les neuf derniers chiffres ;
- `dates_compatibles` : « 12/03/1975 » et « 1975-03-12 », ou une date partielle début
  de l'autre ;
- `nationalites_equivalentes` : « FRA », « français », « Française » ;
- `textes_compatibles` : les mots du plus court se retrouvent dans le plus long, une
  faute de frappe sur une valeur courte, un sigle ; jamais une négation contre une
  affirmation.

ENTRE DEUX ÉCRITS (pièce contre fiche) : `villes_equivalentes`, `adresses_equivalentes`,
`montants_ecrits_egaux` (moins d'un euro) et leur porte `ecrits_equivalents`, que lisent
le contrôle des justificatifs (`conformite_pieces`) et la pose des propositions
(`routers/depot`).
"""

from __future__ import annotations

import re
import unicodedata

# --- Une valeur qui n'en est pas une ---------------------------------------------------

_SANS_VALEUR = frozenset({
    "inconnu", "inconnue", "inconnus", "inconnues", "na", "n a", "nc", "nr", "nd", "neant",
    "sans objet", "ne sait pas", "nsp", "a preciser", "a confirmer", "a completer",
    "a definir", "a determiner", "null", "none", "nan", "vide", "indetermine", "indeterminee",
})
# « Aucun » ne vaut rien À L'ORAL : le client n'a rien dit du champ.
_SANS_VALEUR_A_L_ORAL = frozenset({"aucun", "aucune", "aucuns", "aucunes", "rien"})
_RE_SANS_VALEUR = re.compile(
    r"(?:non|pas|pas encore) (?:precis|renseign|communiq|indiq|specifi|connu|mentionn|evoqu"
    r"|determin|defini|disponible|applicable|aborde|dit|donne|fourni|transmis)\w*(?: .*)?"
)


def _sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in decompose if not unicodedata.combining(c)).lower()


def _forme(valeur) -> str:
    """Minuscules, sans accents, « (e) » retiré, ponctuation en espace, espaces resserrés."""
    texte = _sans_accents(str(valeur))
    texte = re.sub(r"\((?:e|s|es|ne|le)\)", "", texte)
    texte = re.sub(r"[\W_]+", " ", texte)
    return " ".join(texte.split())


def nombre(valeur) -> float | None:
    """« 93000 », « 93 000 € », « 93000.0 », 93000 -> 93000.0 ; None sinon."""
    if isinstance(valeur, bool) or valeur is None:
        return None
    if isinstance(valeur, (int, float)):
        return float(valeur)
    if not isinstance(valeur, str):
        return None
    texte = valeur.strip().lower()
    texte = re.sub(r"\s*(?:€|eur|euro|euros)$", "", texte)
    texte = re.sub(r"[\s  ]", "", texte)
    if re.fullmatch(r"-?\d+(?:[.,]\d+)?", texte):
        return float(texte.replace(",", "."))
    return None


def meme_ecriture(a, b) -> bool:
    """La même valeur à la casse, aux accents, à la ponctuation et aux espaces près ; deux
    nombres égaux au centime."""
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    na, nb = nombre(a), nombre(b)
    if na is not None and nb is not None:
        return abs(na - nb) < 0.01
    return _forme(a) == _forme(b)


def sans_valeur(valeur, *, orale: bool = True) -> bool:
    """La valeur est-elle VIDE de sens (« Non précisé », « Inconnu », « N/A », « - ») ?
    Un nombre ou un oui/non est toujours une valeur."""
    if valeur is None:
        return True
    if isinstance(valeur, (bool, int, float)):
        return False
    if isinstance(valeur, (list, tuple, set)):
        return all(sans_valeur(v, orale=orale) for v in valeur)
    if isinstance(valeur, dict):
        return False
    forme = _forme(valeur)
    if not forme:
        return True
    if forme in _SANS_VALEUR or _RE_SANS_VALEUR.fullmatch(forme):
        return True
    return orale and forme in _SANS_VALEUR_A_L_ORAL


# --- Les montants ----------------------------------------------------------------------

# Arbitrage produit : « s'il n'y a pas plus de 5 à 10 % d'écart, on
# prend la pièce ». Ici, la valeur du bilan.
TOLERANCE_MONTANT_ORAL = 0.10


def montants_proches(ecrit, dit, tolerance: float = TOLERANCE_MONTANT_ORAL) -> bool:
    """Le montant `dit` reste-t-il à `tolerance` près du montant `ecrit` ? L'écart se
    rapporte à la valeur ÉCRITE, celle qui reste."""
    a, b = nombre(ecrit), nombre(dit)
    if a is None or b is None:
        return False
    if a == b:
        return True
    if a == 0:
        return False
    return abs(a - b) <= tolerance * abs(a) + 1e-9


# --- Téléphones, dates, nationalités ---------------------------------------------------


def chiffres_de_telephone(valeur) -> str:
    """Les neuf derniers chiffres d'un numéro (« +33 6 12 34 56 78 », « 06.12.34.56.78 »
    -> « 612345678 ») ; moins de neuf : tous."""
    return "".join(c for c in str(valeur or "") if c.isdigit())[-9:]


def telephones_equivalents(a, b) -> bool:
    """Le même numéro, écrit avec ou sans indicatif, espaces, points ou tirets."""
    ca, cb = chiffres_de_telephone(a), chiffres_de_telephone(b)
    return bool(ca) and ca == cb


_MOIS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}


def date_comparable(valeur) -> str | None:
    """La date en AAAA-MM-JJ, ou sa partie connue (« AAAA-MM », « AAAA ») ; None quand on
    ne sait pas la lire. « 12/03/1975 », « 12 mars 1975 », « 1975-03-12 »."""
    if valeur is None or isinstance(valeur, bool):
        return None
    texte = " ".join(str(valeur).split())
    if not texte:
        return None
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?", texte):
        return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
    if m := re.fullmatch(r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})", texte):
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    if m := re.fullmatch(r"(\d{1,2}|1er|premier)\s+([a-z]+)\s+(\d{4})", _forme(texte)):
        mois = _MOIS.get(m[2])
        if mois:
            jour = 1 if m[1] in ("1er", "premier") else int(m[1])
            return f"{m[3]}-{mois:02d}-{jour:02d}"
    if re.fullmatch(r"\d{4}", texte):
        return texte
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})", texte):
        return f"{m[1]}-{int(m[2]):02d}" if 1 <= int(m[2]) <= 12 else None
    if m := re.fullmatch(r"(\d{1,2})\s*[/.-]\s*(\d{4})", texte):
        return f"{m[2]}-{int(m[1]):02d}" if 1 <= int(m[1]) <= 12 else None
    return None


def dates_compatibles(a, b) -> bool:
    """La même date écrite autrement, ou une date partielle qui est le DÉBUT de l'autre ;
    deux jours différents restent deux dates."""
    da, db = date_comparable(a), date_comparable(b)
    if da is None or db is None:
        return False
    court, long = sorted((da, db), key=len)
    return court == long or long.startswith(court + "-")


def _racine_de_nationalite(valeur: str) -> str:
    """« Française », « français » -> « francais » ; « Italienne » -> « italien »."""
    forme = _forme(valeur)
    for fin, remplace in (("cque", "c"), ("que", "c"), ("enne", "en"), ("e", "")):
        if forme.endswith(fin):
            return forme[: -len(fin)] + remplace
    return forme


def _nationalite_connue(valeur) -> str | None:
    """Le libellé de la table des pièces (« Française ») que la valeur désigne, par son
    code ISO alpha-3, au masculin ou au féminin ; None sinon. Import tardif : la table
    vit avec la lecture des pièces."""
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    from app.services.mistral_ocr import NATIONALITES  # noqa: PLC0415

    brut = valeur.strip()
    if brut.upper() in NATIONALITES:
        return NATIONALITES[brut.upper()]
    racine = _racine_de_nationalite(brut)
    return next(
        (lib for lib in NATIONALITES.values() if _racine_de_nationalite(lib) == racine),
        None,
    )


def nationalites_equivalentes(a, b) -> bool:
    """La même nationalité (« FRA », « français », « Française ») ; une forme que la
    table ne connaît pas se compare à l'écriture près."""
    ca, cb = _nationalite_connue(a), _nationalite_connue(b)
    if ca is not None and cb is not None:
        return ca == cb
    # Pas d'inclusion ici : « Française et américaine » n'est pas « Française ».
    return meme_ecriture(a, b)


# --- Le texte libre --------------------------------------------------------------------

_NEGATIONS = frozenset({"non", "pas", "sans", "ni", "aucun", "aucune", "hors", "ex", "ancien", "ancienne"})
_MOTS_VIDES = frozenset({
    "de", "du", "des", "la", "le", "les", "l", "d", "et", "en", "a", "au", "aux", "pour",
    "par", "sur", "un", "une", "dans", "chez", "avec", "ou",
})
# Une valeur COURTE se compare aussi d'un bloc, à une faute de frappe près.
_VALEUR_COURTE = 20


def _mots(valeur) -> list[str]:
    """Les mots porteurs de sens, dans l'ordre (sans la racine pcs2020)."""
    return [m for m in _forme(valeur).split() if m not in _MOTS_VIDES]


def _negations(valeur) -> frozenset[str]:
    return frozenset(m for m in _forme(valeur).split() if m in _NEGATIONS)


def _distance(a: str, b: str) -> int:
    """Distance d'édition (insertion, suppression, substitution)."""
    if a == b:
        return 0
    precedente = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        courante = [i]
        for j, cb in enumerate(b, 1):
            courante.append(min(precedente[j] + 1, courante[j - 1] + 1, precedente[j - 1] + (ca != cb)))
        precedente = courante
    return precedente[-1]


def _seuil(longueur: int) -> int:
    """L'écart toléré : rien sous 4 lettres, 1 jusqu'à 5, 2 jusqu'à 10, 3 au-delà."""
    if longueur <= 3:
        return 0
    if longueur <= 5:
        return 1
    if longueur <= 10:
        return 2
    return 3


def _sigle_de(sigle: str, mots: list[str]) -> bool:
    """`sigle` est-il fait des initiales d'une suite de mots (« chu », « daf ») ?"""
    if not (2 <= len(sigle) <= 6 and sigle.isalpha()):
        return False
    initiales = "".join(m[0] for m in mots if m)
    return sigle in initiales and len(sigle) <= len(mots)


def textes_compatibles(a, b) -> bool:
    """Deux textes libres disent-ils la même chose, l'un éventuellement plus longuement ?

    - les mots porteurs de sens du plus court se retrouvent dans le plus long, quel que
      soit l'ordre ; un mot de cinq lettres ou plus à une lettre près ;
    - un mot du plus court peut être le SIGLE de mots du plus long ;
    - deux valeurs courtes à une faute de frappe près (« Credit Mutel ») ;
    - jamais un texte qui nie ce que l'autre affirme (« salarié » / « non salarié »)."""
    if a is None or b is None or isinstance(a, (bool, int, float)) or isinstance(b, (bool, int, float)):
        return False
    if meme_ecriture(a, b):
        return True
    if _negations(a) != _negations(b):
        return False
    # Un chiffre ne se tolère pas à une faute près : « 3 rue Hugo » n'est pas
    # « 5 rue Hugo », « 6201Z » n'est pas « 6202Z ».
    if re.findall(r"\d+", str(a)) != re.findall(r"\d+", str(b)):
        return False
    fa, fb = _forme(a).replace(" ", ""), _forme(b).replace(" ", "")
    if not fa or not fb:
        return False
    if max(len(fa), len(fb)) <= _VALEUR_COURTE and _distance(fa, fb) <= _seuil(max(len(fa), len(fb))):
        return True
    ma, mb = _mots(a), _mots(b)
    if not ma or not mb:
        return False
    court, long = (ma, mb) if len(ma) <= len(mb) else (mb, ma)
    longs = set(long)
    for mot in court:
        if mot in longs:
            continue
        if len(mot) >= 5 and any(len(l) >= 5 and _distance(mot, l) <= 1 for l in longs):
            continue
        if _sigle_de(mot, long):
            continue
        return False
    return True



# --- Entre deux écrits : villes, voies, montants --------------------------------------
#
# Cas vus : « ST GERMAIN EN LAYE » contre
# « Saint-Germain-en-Laye », « 125 430,12 » contre « 125 430 », deux écritures de la
# même rue, autant de badges sans désaccord.

# Entre deux ÉCRITS, un montant ne se tolère pas à 10 % : la même valeur au centime
# d'arrondi près (« 125 430,12 » sur la pièce, « 125 430 » sur la fiche).
TOLERANCE_MONTANT_ECRIT = 1.0


def montants_ecrits_egaux(a, b) -> bool:
    """Deux montants écrits à moins d'un euro l'un de l'autre : la même valeur."""
    na, nb = nombre(a), nombre(b)
    return na is not None and nb is not None and abs(na - nb) < TOLERANCE_MONTANT_ECRIT


# Ce qui, dans le nom d'un champ, dit un COMPTE, un TAUX ou une date, jamais un montant.
_PAS_UN_MONTANT = re.compile(
    r"(?:^|_)(?:annee|annees|nombre|nb|parts?|tmi|taux|taeg|age|duree|mois|date|pourcentage|"
    r"pct|quotite|rang|personnes|enfants|telephone|siren|siret|surface|confiance|occurrences|"
    r"exercice|rendement|note|score|code)(?:_|$)"
)
_UN_MONTANT = re.compile(
    r"montant|salaire|revenu|valeur|capital|loyer|impot|plafond|pension|charges|patrimoine|"
    r"epargne|budget|prix|cout|deficit|ifi|plus_value|prelevement|mensualite|versement|"
    r"encours|bic_bnc|recettes|reductions|chiffre_affaires|benefice|dividende|remuneration|"
    r"actif|passif|dette|frais|interets|abondement|cotisation|taxe|resultat|capitaux|"
    r"tresorerie|compte_courant|bilan|prime|rente|indemnit|garanti|solde|apport|_eur$"
)


def _attribut(champ: str) -> str:
    """Le dernier morceau d'un chemin pointé, en snake_case : les clés du bilan
    sont en camelCase (`nbParts`, `personnesACharge`), les motifs en snake_case."""
    attribut = str(champ).split(".")[-1]
    return re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", attribut).lower()


def est_un_montant(champ: str) -> bool:
    """Le champ (chemin pointé `personne1.revenuAnnuel`, ou nom d'attribut) est-il un
    montant ? Un compte, un taux, une année ne le sont jamais : une demi-part n'est pas
    un centime d'arrondi."""
    attribut = _attribut(champ)
    if _PAS_UN_MONTANT.search(attribut):
        return False
    return bool(_UN_MONTANT.search(attribut))


# raccourci: sans référentiel des communes, la ville se
# ramène à une forme : cedex retiré, arrondissement final retiré, article de tête
# retiré, « saint » ramené à « st ». Plafond : « Boulogne » ne vaut pas
# « Boulogne-Billancourt », deux homonymes de départements différents se valent (le
# code postal, comparé avant, les départage dans `conformite_pieces`). Upgrade : porter
# le référentiel si un cabinet remonte un faux écart de ce genre.
_ARTICLES_DE_VILLE = ("le ", "la ", "les ", "l ")
_RE_CEDEX = re.compile(r"\bcedex\b(?:\s*\d+)?", re.IGNORECASE)
_RE_ARRONDISSEMENT = re.compile(
    r"\s\d{1,2}\s*(?:e|eme|er|ere)?(?:\s*(?:arrondissement|arrdt|arr))?$"
)


def _forme_de_ville(valeur) -> str:
    forme = _forme(_RE_CEDEX.sub(" ", str(valeur or "")))
    forme = _RE_ARRONDISSEMENT.sub("", forme).strip()
    for article in _ARTICLES_DE_VILLE:
        if forme.startswith(article):
            forme = forme[len(article):]
            break
    mots = {"saint": "st", "sainte": "ste"}
    return " ".join(mots.get(m, m) for m in forme.split())


def villes_equivalentes(a, b) -> bool:
    """« Rochelle » et « La Rochelle », « ST GERMAIN EN LAYE » et
    « Saint-Germain-en-Laye », « PARIS 15E ARRONDISSEMENT » et « Paris », « LYON
    CEDEX 03 » et « Lyon » : la même commune."""
    if not a or not b:
        return False
    # Deux arrondissements nommés de part et d'autre (« Paris 15 », « Paris
    # 16 ») sont deux lieux ; un seul côté qui le nomme reste la même ville.
    arr_a = _RE_ARRONDISSEMENT.search(_forme(_RE_CEDEX.sub(" ", str(a))))
    arr_b = _RE_ARRONDISSEMENT.search(_forme(_RE_CEDEX.sub(" ", str(b))))
    if arr_a and arr_b and re.sub(r"\D", "", arr_a.group()) != re.sub(r"\D", "", arr_b.group()):
        return False
    fa, fb = _forme_de_ville(a), _forme_de_ville(b)
    return bool(fa) and fa == fb


# Les types de voie et leurs abréviations (norme AFNOR XP Z10-011), avec les mots d'un
# complément d'adresse : aucun ne NOMME la voie, ils ne tranchent pas entre deux
# écritures. Formes sans accent ni majuscule.
TYPES_DE_VOIE = frozenset({
    "allee", "all", "avenue", "av", "ave", "boulevard", "bd", "bld", "boul", "carrefour", "car",
    "chaussee", "chs", "chemin", "che", "ch", "chem", "cite", "cit", "clos", "corniche", "cor",
    "cote", "cours", "crs", "descente", "dsc", "digue", "dig", "domaine", "dom", "esplanade",
    "esp", "faubourg", "fg", "fbg", "hameau", "ham", "impasse", "imp", "lieu", "dit", "ld",
    "lieudit", "lotissement", "lot", "mail", "montee", "mte", "parc", "parvis", "passage",
    "pas", "pass", "place", "pl", "placette", "plateau", "plt", "promenade", "prom", "quai",
    "qua", "quartier", "r", "rue", "ruelle", "rle", "residence", "res", "rocade", "rond",
    "point", "rpt", "route", "rte", "rt", "sente", "sentier", "sq", "square", "terrasse",
    "tsse", "traverse", "tra", "venelle", "villa", "vla", "voie", "zone", "za", "zac", "zi",
    "batiment", "bat", "bt", "immeuble", "imm", "appartement", "apt", "appt", "app",
    "escalier", "esc", "etage", "et", "entree", "porte", "bp", "cs", "tsa",
})
_ARTICLES_ADRESSE = frozenset({"de", "du", "des", "la", "le", "les", "d", "l", "a", "au", "aux", "en"})
_SUFFIXES_DE_NUMERO = frozenset({"bis", "ter", "quater", "b", "c"})


def _numeros(mots: list[str]) -> set[str]:
    return {m for m in mots if any(c.isdigit() for c in m)}


def _distinctifs(mots: list[str]) -> set[str]:
    """Les mots qui NOMMENT la voie, au pluriel près (raccourci : le « s » ou le
    « x » final retiré, plutôt qu'une racinisation complète)."""
    return {
        re.sub(r"(?<=\w{3})[sx]$", "", m) for m in mots
        if m not in TYPES_DE_VOIE and m not in _ARTICLES_ADRESSE
        and m not in _SUFFIXES_DE_NUMERO and not any(c.isdigit() for c in m)
    }


def adresses_equivalentes(a, b) -> bool:
    """Deux VOIES disent-elles le même lieu, écrites autrement ?

    Le type de voie et ses abréviations ne tranchent pas (« R. » et « rue », « bd » et
    « boulevard »), ni les compléments (bâtiment, résidence), ni les articles, ni un
    numéro présent d'un seul côté ; deux numéros différents, si. Les mots qui nomment la
    voie se retrouvent de part et d'autre.

    raccourci: sans rangement d'adresse, une chaîne complète
    (« 8 avenue Foch, 69006 Lyon ») ne se ramène pas à sa voie : le code postal compte
    comme un numéro et la ville comme un mot de la voie (sens prudent : l'écart reste
    proposé). Upgrade : porter le rangement si une pièce le montre."""
    if not a or not b:
        return False
    mots_a, mots_b = _forme(a).split(), _forme(b).split()
    num_a, num_b = _numeros(mots_a), _numeros(mots_b)
    if num_a and num_b and not (num_a <= num_b or num_b <= num_a):
        return False
    dist_a, dist_b = _distinctifs(mots_a), _distinctifs(mots_b)
    if not dist_a or not dist_b:
        return False
    return dist_a <= dist_b or dist_b <= dist_a


_RE_VILLE = re.compile(r"(?:^|_)(?:ville|commune|localite)(?:_|$)|^lieu_naissance$")
_RE_ADRESSE = re.compile(r"(?:^|_)adresse(?:_|$)|(?:^|_)voie(?:_|$)|(?:^|_)siege(?:_|$)")


def ecrits_equivalents(champ: str, tenue, nouvelle) -> bool:
    """La valeur `nouvelle` (lue sur une pièce) dit-elle ce que la fiche `tenue` porte
    déjà, écrite autrement ? Sa nature se lit au NOM du champ.

    Réduit à ce que la pose d'une proposition demande : un montant au centime d'arrondi près, une
    ville, une voie, sinon la même écriture (casse, accents, ponctuation). Pas de
    tolérance d'orthographe entre deux écrits. Strict sur la voie :
    une nouvelle valeur qui porte un numéro absent de la fiche la COMPLÈTE, elle n'est
    pas équivalente."""
    if sans_valeur(tenue, orale=False) or sans_valeur(nouvelle, orale=False):
        return False
    if nombre(tenue) is not None and nombre(nouvelle) is not None:
        if est_un_montant(champ):
            return montants_ecrits_egaux(tenue, nouvelle)
        return meme_ecriture(tenue, nouvelle)
    if meme_ecriture(tenue, nouvelle):
        return True
    attribut = _attribut(champ)
    if _RE_VILLE.search(attribut):
        return villes_equivalentes(tenue, nouvelle)
    if _RE_ADRESSE.search(attribut):
        apporte = _numeros(_forme(nouvelle).split()) - _numeros(_forme(tenue).split())
        return not apporte and adresses_equivalentes(tenue, nouvelle)
    return False
