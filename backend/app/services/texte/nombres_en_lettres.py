"""LES NOMBRES QU'UNE PROSE ECRIT EN TOUTES LETTRES.

Module pur, sans config. La normalisation des accents vit ici
(`sans_diacritiques`).

Ecrit pour le VERIF du rapport d'adequation, qui relisait les chiffres ecrits
EN CHIFFRES et laissait passer tout le reste. Le trou s'est vu a l'usage
(appel reel sur un dossier) : la consigne dit au modele de n'ecrire
aucun chiffre - les tableaux du document les portent deja - et le modele obeit
a la lettre en ecrivant « proche de quarante-cinq pour cent », « pres de trois
millions d'euros », « quarante-et-un pour cent ». Sur ce dossier-la ils etaient
tous exacts, verifies un par un. Rien ne le garantissait : le garde qui
interdit qu'un chiffre d'un document vienne d'un modele ne voyait pas ceux-la.

DEUX REGLES DE PRUDENCE COMMANDENT CE FICHIER, et elles disent la meme chose :
mieux vaut manquer un nombre que d'en inventer un.

1. **RIEN N'EST RECONNU SANS UNITE.** « les deux contrats », « une allocation »,
   « un conseil » sont du francais ordinaire, pas des valeurs ; les compter
   ferait rejeter des phrases justes pour un « deux » de liaison. Seule une
   sequence de mots-nombres SUIVIE d'une unite (pour cent, euros, ans, mois)
   est lue comme un nombre - c'est-a-dire exactement la forme sous laquelle un
   chiffre se presente comme une valeur du dossier.

2. **UNE SEQUENCE QU'ON NE SAIT PAS COMPOSER NE REND RIEN.** Aucune valeur
   approchee, aucun repli : ce module sert un garde, et un garde qui devine se
   trompe dans les deux sens.

Les approximations du langage (« pres de », « environ », « plus de ») ne sont
PAS retirees du nombre qu'elles precedent : « pres de trois millions » vaut
trois millions ici. C'est voulu - le garde compare a l'assiette du dossier, et
c'est le nombre cite qui doit s'y trouver.

LA REGLE 1 A DEUX EXCEPTIONS, et un audit sur trois
dossiers reels les a imposees : « plus de vingt fois celle de ses actifs » est
passe au garde, calcule par le modele, parce que « fois » n'etait pas une unite
et que « vingt » ne compte qu'avec une unite.

- **UNE DIZAINE, UNE CENTAINE OU UNE ECHELLE FAIT UN NOMBRE A ELLE SEULE.**
  Le francais ordinaire compte avec les petits nombres (« les deux contrats »,
  « trois poches », « un conseil ») ; il n'ecrit pas « vingt », « cent » ou
  « un million » par liaison. Une sequence qui porte un de ces mots est une
  valeur, unite ou non. « cent » juste apres « pour » est l'unite « pour
  cent », jamais un nombre.
- **« FOIS » EST UNE UNITE, A PARTIR DE DEUX.** « trois fois plus », « deux
  fois par an » sont des valeurs ; « une fois le contrat ouvert » est une
  tournure, et l'unite seule ne la change pas en nombre.

Ce que ca ne desserre pas : « les deux contrats », « quatre solutions », « un
contrat neuf » restent du francais ordinaire, et un test le garde.

TROIS FORMES DE PLUS :

- **« X VIRGULE Y » EST UN SEUL NOMBRE.** « quatre virgule cinq pour cent » se
  lisait 5 (le « quatre » sans unite tombait) : 4,5 desormais. Les decimales se
  composent comme un nombre (« virgule vingt-cinq » : ,25), sinon chiffre a
  chiffre (« zero virgule huit cinq » : 0,85).
- **LES FRACTIONS EN LETTRES SONT DES PARTS** (`fractions_ecrites`) : « la
  moitie », « les deux tiers », « un quart du versement » passaient le garde.
  Elles se lisent en pour cent (50, 66,67, 25), la forme sous laquelle le
  dossier porte une part. « Un tiers » n'en est une que suivi d'un complement
  (« un tiers du patrimoine ») : « un tiers de confiance », « attendre un
  tiers » sont du francais du metier, pas des parts.
- **« DOUBLE », « TRIPLE », « QUADRUPLE » (le verbe) VALENT DEUX, TROIS,
  QUATRE FOIS**, comme « deux fois plus ». L'adjectif (« une double
  imposition ») ne compte pas.

DEUX AJOUTS (banc du rapport d'adequation) :

- **CHAQUE NOMBRE GARDE SON UNITE** (`nombres_ecrits_avec_unite`) : « plus de
  vingt ans » passait le VERIF parce que 20 (%) figurait au dossier. Le VERIF
  compare desormais une duree a une duree ; il lui faut savoir ce que le nombre
  compte (pour cent, euros, duree, fois). L'unite se lit au MOT ENTIER : « deux
  anciens contrats » ne se lit plus « deux ans » par son prefixe.
- **LES ORDINAUX SE LISENT, AVEC UNE UNITE DE DUREE** : « des la troisieme
  annee » passait sans etre relu. « troisieme », « vingt-troisieme » valent 3 et
  23 devant « annee », « an », « mois » ; sans elle (« le vingtieme siecle », « la
  troisieme fois »), rien. « premier » et « second » restent du francais
  ordinaire (« votre premier versement ») et ne se lisent pas.
"""

from __future__ import annotations

import re
import unicodedata


def sans_diacritiques(texte) -> str:
    """Le texte sans ses accents ni signes diacritiques, casse et espaces intacts."""
    decompose = unicodedata.normalize("NFD", str(texte or ""))
    return "".join(c for c in decompose if unicodedata.category(c) != "Mn")

#: Les mots-nombres, sans accent (la comparaison passe par `sans_diacritiques`, en minuscules).
_UNITES = {
    "zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4,
    "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
    "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15,
    "seize": 16,
}
_DIZAINES = {
    "vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50,
    "soixante": 60, "septante": 70, "octante": 80, "nonante": 90,
}
_MOTS = {**_UNITES, **_DIZAINES, "cent": 100, "cents": 100}
#: Les multiplicateurs, qui ferment un groupe et le multiplient.
_ECHELLES = {
    "mille": 1000, "milles": 1000,
    "million": 10**6, "millions": 10**6,
    "milliard": 10**9, "milliards": 10**9,
}
#: Les liants qui n'ajoutent rien mais tiennent la sequence (« quarante et un »,
#: « quatre-vingt-dix »). Le trait d'union est traite comme une espace.
_LIANTS = {"et"}

#: SANS UNITE, PAS DE NOMBRE (regle 1). « d' » couvre « millions d'euros ». Chaque unite
#: dit ce que le nombre compte (cf. l'en-tete) ; elle se lit au mot entier.
_UNITES_FINALES = {
    "pourcent": "pourcent", "%": "pourcent",
    "euros": "euro", "euro": "euro", "eur": "euro",
    "ans": "duree", "an": "duree", "annees": "duree", "annee": "duree", "mois": "duree",
}
#: L'unite en deux mots.
_UNITE_POUR_CENT = "pour cent"

#: Ce qu'un nombre compte : une part, un montant, une duree, un multiple.
POURCENT, EURO, DUREE, FOIS = "pourcent", "euro", "duree", "fois"

#: « fois » est une unite, mais seulement a partir de deux : « une fois le
#: contrat ouvert » est une tournure (cf. l'en-tete).
_UNITE_MULTIPLICATIVE = "fois"

#: Les mots qui font un nombre SANS unite (cf. l'en-tete) : une dizaine, une
#: centaine, une echelle. Les unites (zero a seize) ne sont pas dedans.
_MOTS_QUI_FONT_UN_NOMBRE = set(_DIZAINES) | {"cent", "cents"} | set(_ECHELLES)

_MOTS_CONNUS = set(_MOTS) | set(_ECHELLES) | _LIANTS

#: L'ordinal se forme sur le cardinal (« trois » -> « troisieme ») ; trois cardinaux
#: perdent ou changent leur fin (« cinquieme », « neuvieme », « quatrieme »).
_ORDINAUX_IRREGULIERS = {"cinqu": "cinq", "neuv": "neuf"}


def _cardinal_de_l_ordinal(mot: str) -> str | None:
    """Le mot-nombre cardinal d'un ordinal (« troisieme » -> « trois »), ou None."""
    nu = sans_diacritiques(mot).lower()
    for fin in ("iemes", "ieme"):
        if nu.endswith(fin) and len(nu) > len(fin):
            base = nu[: -len(fin)]
            base = _ORDINAUX_IRREGULIERS.get(base, base)
            for candidat in (base, base + "e"):
                if candidat in _MOTS or candidat in _ECHELLES:
                    return candidat
    return None

#: Le separateur decimal ecrit en lettres (« quatre virgule cinq »).
_VIRGULE = "virgule"

#: Les fractions : le denominateur que le mot porte. « moitie » a son numerateur en
#: lui-meme ; les autres le prennent du mot-nombre qui les precede.
_FRACTIONS = {
    "moitie": 2, "moities": 2, "tiers": 3, "quart": 4, "quarts": 4,
    "cinquieme": 5, "cinquiemes": 5, "dixieme": 10, "dixiemes": 10,
}
#: Ce qui suit une fraction quand elle est une part (« un tiers DU patrimoine »).
_COMPLEMENTS = {"de", "du", "des", "d"}
#: Ce qui fait d'« un tiers de ... » une personne et non une part.
_TIERS_PERSONNE = {"confiance", "payeur", "payant", "beneficiaire", "garant", "detenteur"}
#: Les articles qui portent une fraction de numerateur un (« le tiers du capital »).
_ARTICLES = {"le", "la", "les", "un", "une", "l"}

#: Les verbes multiplicatifs, au participe et a l'infinitif (« a double », « doubler »),
#: lus AVEC leurs accents : sans eux, le participe se confondrait avec l'adjectif.
_MULTIPLICATIFS = re.compile(
    "^(doubl|tripl|quadrupl)(\u00e9|\u00e9e|\u00e9s|\u00e9es|er)$"
)
_FACTEUR = {"doubl": 2, "tripl": 3, "quadrupl": 4}


def composer(mots: list[str]) -> float | None:
    """La valeur d'une suite de mots-nombres, ou None si elle ne se compose pas.

    « quarante cinq » -> 45, « cent trente mille » -> 130000,
    « trois millions » -> 3000000. Une suite vide, ou qui ne porte aucun
    mot-nombre, rend None : ce module ne devine pas (regle 2).
    """
    total, groupe, vu = 0.0, 0.0, False
    for brut in mots:
        mot = sans_diacritiques(brut).lower()
        if mot in _LIANTS:
            continue
        if mot in _ECHELLES:
            # « mille » seul vaut mille : le groupe implicite est 1.
            groupe = (groupe or 1.0) * _ECHELLES[mot]
            total += groupe
            groupe, vu = 0.0, True
            continue
        if mot not in _MOTS:
            return None
        valeur = _MOTS[mot]
        vu = True
        # « cent » et les dizaines multiplient ce qui precede dans le groupe
        # (« deux cents », « quatre-vingts »), les unites s'y ajoutent.
        if valeur == 100:
            groupe = (groupe or 1.0) * 100
        # LE VINGT MULTIPLICATIF DU FRANCAIS : « quatre-vingt » vaut 4 x 20, et
        # c'est le seul cas ou une unite MULTIPLIE une dizaine. Sans cette
        # ligne, « quatre-vingt-dix » ne se composait pas du tout - donc un
        # « quatre-vingt-dix pour cent » passait le garde sans etre relu.
        elif valeur == 20 and 0 < groupe < 10:
            groupe *= 20
        elif groupe and groupe % 100 == 0 and valeur >= 20:
            groupe += valeur
        elif groupe and valeur < 20 and groupe % 10 == 0:
            groupe += valeur
        elif groupe:
            return None
        else:
            groupe = float(valeur)
    if not vu:
        return None
    return total + groupe


def _mots(texte: str) -> list[str]:
    # Le trait d'union lie les mots d'un nombre (« quatre-vingt-dix ») : il vaut
    # une espace. L'apostrophe ferme « millions d'euros ».
    # Les tirets sont ecrits EN ECHAPPEMENT : un garde typographique interdit
    # le cadratin en clair - y compris dans une classe de caracteres qui le
    # CHERCHE.
    plat = re.sub("[-\u2011\u2013\u2014'\u2019]", " ", texte)
    return [m for m in re.split(r"[^0-9A-Za-zÀ-ÿ%]+", plat) if m]


def _composer_decimal(mots: list[str]) -> float | None:
    """« quatre virgule cinq » -> 4.5 ; « zero virgule huit cinq » -> 0.85 ;
    « quatre virgule zero cinq » -> 4.05 ; « deux virgule cinq millions » -> 2 500 000.
    Sans virgule, `composer`.

    DEUX FORMES QUI SE PERDAIENT : l'echelle qui ferme le
    nombre multiplie le TOUT, pas les seules decimales (« deux virgule cinq millions » se
    lisait 2,5 : un dossier qui porte un taux de 2,5 % laissait passer deux millions et
    demi ecrits par le modele) ; un « zero » en tete des decimales se lit chiffre a
    chiffre (« virgule zero cinq » : ,05, et non ,5)."""
    nus = [sans_diacritiques(m).lower() for m in mots]
    if _VIRGULE not in nus:
        return composer(mots)
    rang = nus.index(_VIRGULE)
    entier = composer(mots[:rang])
    decimales = mots[rang + 1 :]
    facteur = 1
    while decimales and sans_diacritiques(decimales[-1]).lower() in _LIANTS:
        decimales = decimales[:-1]
    if decimales and sans_diacritiques(decimales[-1]).lower() in _ECHELLES:
        facteur = _ECHELLES[sans_diacritiques(decimales[-1]).lower()]
        decimales = decimales[:-1]
    if entier is None or not decimales or any(sans_diacritiques(m).lower() in _ECHELLES for m in decimales):
        return None
    chiffre_a_chiffre = all(sans_diacritiques(m).lower() in _UNITES and _UNITES[sans_diacritiques(m).lower()] < 10 for m in decimales)
    valeur = None if sans_diacritiques(decimales[0]).lower() == "zero" else composer(decimales)
    if valeur is not None and float(valeur).is_integer():
        chiffres = str(int(valeur))
    elif chiffre_a_chiffre:
        # Chiffre a chiffre : « huit cinq » se lit 85 apres la virgule, « zero cinq » 05.
        chiffres = "".join(str(_UNITES[sans_diacritiques(m).lower()]) for m in decimales)
    else:
        return None
    return round(float(f"{int(entier)}.{chiffres}") * facteur, 6)


def fractions_ecrites(texte: str) -> list[float]:
    """Les parts qu'un texte ecrit en lettres (« la moitie », « les deux tiers »),
    en pour cent, dans l'ordre de lecture (cf. l'en-tete)."""
    mots = _mots(texte or "")
    nus = [sans_diacritiques(m).lower() for m in mots]
    trouvees: list[float] = []
    for i, mot in enumerate(nus):
        if mot not in _FRACTIONS:
            continue
        denominateur = _FRACTIONS[mot]
        avant = nus[i - 1] if i > 0 else ""
        apres = nus[i + 1] if i + 1 < len(nus) else ""
        suivant = nus[i + 2] if i + 2 < len(nus) else ""
        if mot.startswith("moitie"):
            numerateur = 1
        elif avant in _UNITES and _UNITES[avant] >= 2:
            numerateur = _UNITES[avant]
        elif avant in _ARTICLES or avant in ("un", "une"):
            # Numerateur un : une part seulement si un complement suit, et pas une
            # personne (« un tiers de confiance »).
            if apres not in _COMPLEMENTS or suivant in _TIERS_PERSONNE:
                continue
            numerateur = 1
        else:
            continue
        trouvees.append(round(100 * numerateur / denominateur, 2))
    return trouvees


def multiplicatifs_ecrits(texte: str) -> list[float]:
    """« a double », « triplee », « doubler » : deux, trois, quatre fois (cf. l'en-tete)."""
    trouves: list[float] = []
    for mot in _mots(texte or ""):
        forme = _MULTIPLICATIFS.match(unicodedata.normalize("NFC", mot.lower()))
        if forme:
            trouves.append(float(_FACTEUR[forme.group(1)]))
    return trouves


def nombres_ecrits(texte: str) -> list[float]:
    """Les nombres qu'un texte ecrit EN TOUTES LETTRES, unite exigee.

    Rend la liste des valeurs, dans l'ordre de lecture. Un texte sans aucune
    sequence reconnue rend une liste vide - c'est le cas le plus frequent, et
    ce n'est pas une anomalie. Les fractions et les verbes multiplicatifs suivent
    (`fractions_ecrites`, `multiplicatifs_ecrits`).
    """
    return [valeur for valeur, _unite in nombres_ecrits_avec_unite(texte)]


def _unite_qui_suit(mots: list[str], j: int) -> str | None:
    """L'unite qui suit la sequence finie en `j` (`POURCENT`, `EURO`, `DUREE`, `FOIS`), ou None.

    L'ELISION SE SAUTE, et elle a fait manquer le cas le plus visible :
    « trois millions d'euros » devient « trois millions d euros » une
    fois l'apostrophe traitee comme une espace, et l'unite cherchee
    tombait sur « d euros ». Un mot d'une seule lettre n'est jamais une
    unite - c'est une elision."""
    k = j
    while k < len(mots) and len(mots[k]) == 1 and mots[k].isalpha():
        k += 1
    suivants = [sans_diacritiques(m).lower() for m in mots[k : k + 2]]
    if not suivants:
        return None
    if " ".join(suivants) == _UNITE_POUR_CENT:
        return POURCENT
    if suivants[0] == _UNITE_MULTIPLICATIVE:
        return FOIS
    return _UNITES_FINALES.get(suivants[0])


def nombres_ecrits_avec_unite(texte: str) -> list[tuple[float, str | None]]:
    """Les nombres qu'un texte ecrit en toutes lettres, chacun avec ce qu'il compte
    (`POURCENT`, `EURO`, `DUREE`, `FOIS`, ou None pour une dizaine sans unite), dans
    l'ordre de lecture ; les fractions comptent en pour cent, les verbes multiplicatifs
    en fois (cf. l'en-tete)."""
    if not texte:
        return []
    mots = _mots(texte)
    trouves: list[tuple[float, str | None]] = []
    i = 0
    while i < len(mots):
        nu = sans_diacritiques(mots[i]).lower()
        ordinal_en_tete = _cardinal_de_l_ordinal(mots[i])
        if (nu not in _MOTS_CONNUS or nu in _LIANTS) and ordinal_en_tete is None:
            i += 1
            continue
        # « pour cent » : le « cent » est l'unite du nombre qui precede, deja
        # lu avec lui - jamais un nombre a lui seul.
        if nu in ("cent", "cents") and i > 0 and sans_diacritiques(mots[i - 1]).lower() == "pour":
            i += 1
            continue
        j = i
        virgule_vue = False
        ordinal: str | None = None
        while j < len(mots):
            if sans_diacritiques(mots[j]).lower() in _MOTS_CONNUS:
                j += 1
            elif (
                sans_diacritiques(mots[j]).lower() == _VIRGULE
                and not virgule_vue
                and j + 1 < len(mots)
                and sans_diacritiques(mots[j + 1]).lower() in _MOTS
            ):
                # « quatre virgule cinq » : un seul nombre (cf. l'en-tete).
                virgule_vue = True
                j += 1
            elif not virgule_vue and _cardinal_de_l_ordinal(mots[j]) is not None:
                # L'ordinal ferme la sequence (« vingt-troisieme ») : il vaut son cardinal.
                ordinal = _cardinal_de_l_ordinal(mots[j])
                j += 1
                break
            else:
                break
        # La sequence ne compte que si une UNITE la suit (regle 1).
        unite = _unite_qui_suit(mots, j)
        # « et » en fin de sequence n'appartient pas au nombre.
        fin = j
        while fin > i and sans_diacritiques(mots[fin - 1]).lower() in _LIANTS:
            fin -= 1
        sequence = list(mots[i:fin])
        if ordinal is not None:
            # UN ORDINAL NE COMPTE QUE DES ANNEES OU DES MOIS (cf. l'en-tete).
            sequence[-1] = ordinal
            if unite == DUREE:
                valeur = composer(sequence)
                if valeur is not None:
                    trouves.append((round(valeur, 2), DUREE))
            i = j
            continue
        avec_unite = unite in (POURCENT, EURO, DUREE)
        fait_un_nombre = any(sans_diacritiques(m).lower() in _MOTS_QUI_FONT_UN_NOMBRE for m in sequence)
        multiplicatif = unite == FOIS
        if avec_unite or fait_un_nombre or multiplicatif:
            valeur = _composer_decimal(sequence)
            # « une fois » n'est pas un nombre (cf. l'en-tete) : l'unite
            # multiplicative ne compte qu'a partir de deux.
            if valeur is not None and (avec_unite or fait_un_nombre or valeur >= 2):
                trouves.append((round(valeur, 2), unite))
        i = j
    return (
        trouves
        + [(v, POURCENT) for v in fractions_ecrites(texte)]
        + [(v, FOIS) for v in multiplicatifs_ecrits(texte)]
    )
