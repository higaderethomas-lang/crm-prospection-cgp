"""Socle de lecture déterministe des pièces, partagé par tous les lecteurs.

Ces helpers servent plusieurs lecteurs : ils y étaient privés, ils sont
devenus communs.

Noms PUBLICS ici (c'est un module partagé) ; les lecteurs qui les
importaient sous leur ancien nom privé les réaliasent à l'import, pour que
leur logique ne bouge pas d'une ligne.
"""

import re
import unicodedata

# ---------------------------------------------------------------------------
# Normalisation du texte et des nombres.
# ---------------------------------------------------------------------------

# Séparateurs de milliers rencontrés dans la couche texte d'un PDF DGFiP :
# espace normale, tabulation, insécable (U+00A0), insécable étroite
# (U+202F), fine (U+2009). Le point y sert aussi de séparateur.
_ESPACES = " \t   "
_CLASSE_ESPACES = r"[ \t   .]"

# Un montant CRÉDIBLE porte des décimales, un séparateur de milliers, ou
# fait au moins trois chiffres. Cette prudence évite de ramasser le « 1 »
# de « déclarant 1 » ; elle ne vaut que pour les euros, un nombre de parts
# est légitimement à un chiffre (il garde `premier_nombre`).
_MONTANT_CREDIBLE = re.compile(
    rf"(?<![\d,.])(-?\d{{1,3}}(?:{_CLASSE_ESPACES}\d{{3}})+(?:,\d+)?"
    rf"|-?\d+,\d+|-?\d{{3,}})(?![\d])"
)
_NOMBRE_QUELCONQUE = re.compile(rf"-?\d[\d{_ESPACES}.]*(?:,\d+)?")
_DATE_QUELCONQUE = re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b")
_MILLESIME = re.compile(r"\b(19|20)\d{2}\b")
_PARENTHESE = re.compile(r"\([^)]{0,40}\)")
_EMPHASE = re.compile(r"\*\*|__")


# Signes que les traitements de texte substituent à l'apostrophe et à
# l'espace ordinaires, et qui font silencieusement échouer toute ancre
# écrite au clavier (« date d'effet » ne trouve pas « date d’effet »).
# Chaque substitution est de LONGUEUR ÉGALE : l'indexation reste valide.
_EQUIVALENTS = str.maketrans({
    "’": "'",  # apostrophe typographique, celle de Word et des PDF soignés
    "‘": "'",
    "ʼ": "'",
    "´": "'",
    " ": " ",  # espace insécable
    " ": " ",  # espace fine insécable
    # Demi-cadratin et cadratin, vus sur des libellés de relevés. Écrits en
    # échappement Unicode et pas en clair : la règle typographique du repo
    # les interdit partout, y compris dans une chaîne, et le job de CI dédié
    # les refuserait. Ce sont les seuls endroits où on les NOMME, pour les
    # faire disparaître.
    "\u2013": "-",
    "\u2014": "-",
})


def sans_accents(texte: str) -> str:
    """Minuscule sans accents, pour des ancres robustes (« Impôt » et
    « IMPOT » sont la même ancre). La longueur est préservée : les
    appelants indexent le texte d'origine avec les positions trouvées
    ici.

    **Les apostrophes typographiques y sont ramenées à l'apostrophe droite**.
    Sans cela, toute ancre contenant une apostrophe - « date
    d'effet », « facture d'électricité », « montant de l'épargne » - échoue
    en silence sur un PDF produit par un traitement de texte, et le champ
    ressort vide sans que rien ne le signale. Le corpus de test n'emploie
    que l'apostrophe droite : le défaut ne s'y voit pas, il se voit en
    production. Même traitement pour les espaces insécables.
    """
    decompose = unicodedata.normalize("NFD", texte.lower().translate(_EQUIVALENTS))
    return "".join(c for c in decompose if not unicodedata.combining(c))


def sans_markdown(brut: str) -> str:
    """Ligne débarrassée de l'habillage que rend un OCR (gras, barres de
    tableau)."""
    return _EMPHASE.sub("", brut).strip().strip("|").strip()


def parser_montant(brut: str | None) -> float | None:
    """« 12 345,67 € » / « 12 345 » -> 12345.67. None si non parsable."""
    if brut is None:
        return None
    valeur = brut.strip()
    for espace in _ESPACES:
        valeur = valeur.replace(espace, "")
    valeur = valeur.replace("€", "").replace("EUR", "").replace("eur", "")
    valeur = valeur.replace(",", ".").strip()
    valeur = re.sub(r"[^0-9.\-]", "", valeur)
    if not re.fullmatch(r"-?\d+(\.\d+)?", valeur or ""):
        return None
    return float(valeur)


def parser_date_fr(brut: str | None) -> str | None:
    """« 25/07/2025 » -> « 2025-07-25 ». Rend déjà les dates ISO telles
    quelles. None si rien de datable."""
    if not brut:
        return None
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", brut)
    if iso:
        return iso.group(0)
    fr = re.search(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b", brut)
    if not fr:
        return None
    jour, mois, annee = fr.groups()
    return f"{annee}-{int(mois):02d}-{int(jour):02d}"


def premier_montant(*valeurs: float | None) -> float | None:
    """Première valeur RENSEIGNÉE, zéro compris (un chaînage par `or`
    ferait disparaître les zéros légitimes de l'avis)."""
    for valeur in valeurs:
        if valeur is not None:
            return valeur
    return None


def premier_nombre(texte_sa: str, ancre: str, fenetre: int = 30) -> float | None:
    """Premier nombre QUELCONQUE dans la fenêtre qui suit une ancre : pour
    ce qui est légitimement à un chiffre (parts, personnes à charge)."""
    idx = texte_sa.find(ancre)
    if idx == -1:
        return None
    segment = texte_sa[idx + len(ancre): idx + len(ancre) + fenetre]
    trouve = _NOMBRE_QUELCONQUE.search(segment)
    return parser_montant(trouve.group(0)) if trouve else None


def montant_seul(cellule: str) -> float | None:
    """Montant d'un fragment qui ne contient QUE lui (et sa devise).

    Un « 0 » y est une valeur explicite de l'avis, pas un chiffre ramassé
    au passage : la prudence de `_MONTANT_CREDIBLE` ne s'y applique pas.
    « Pensions alimentaires perçues 0 » vaut bien zéro.
    """
    nue = sans_accents(cellule).strip()
    nue = re.sub(r"(eur|€)\s*$", "", nue).strip()
    if not nue or not re.fullmatch(rf"-?[\d{_ESPACES}.,]+", nue):
        return None
    return parser_montant(nue)


def montant_de_rubrique(texte: str, *ancres: str) -> float | None:
    """Montant d'une RUBRIQUE : l'ancre doit OUVRIR sa ligne (ou sa cellule
    de tableau), son montant la ferme.

    Une recherche de sous-chaîne traverse les titres : « Impôt sur le
    revenu - Prélèvements sociaux - Revenus de l'année 2023 » est un
    SOUS-TITRE, et une lecture naïve y trouvait « prélèvements sociaux »
    puis rendait 2023 euros de prélèvements (leçon MBK).

    Rien de chiffré sur la ligne trouvée ne clôt la recherche : c'était un
    titre de section portant le même mot, la vraie rubrique est plus bas.
    """
    for ancre in ancres:
        valeur = montant_de_rubrique_une_ancre(texte, sans_accents(ancre))
        if valeur is not None:
            return valeur
    return None


def montant_de_rubrique_une_ancre(texte: str, ancre: str) -> float | None:
    lignes = texte.splitlines()
    for rang, ligne in enumerate(lignes):
        cellules = [sans_markdown(c) for c in ligne.split("|")] if "|" in ligne else []
        nue = sans_markdown(ligne)
        ouvre = sans_accents(nue).startswith(ancre)
        cellule = next(
            (k for k, c in enumerate(cellules) if sans_accents(c).startswith(ancre)),
            None,
        )
        if not ouvre and cellule is None:
            continue
        if cellule is not None:
            for suivante in cellules[cellule + 1:]:
                montant = montant_seul(suivante)
                if montant is not None:
                    return montant
        if ouvre:
            reste = nue[len(ancre):]
            # Un millésime qui suit le libellé APPARTIENT au libellé
            # (« Plafond pour les revenus 2024 ») : sans cela, la rubrique
            # vaudrait 2 024 euros.
            reste = re.sub(r"^[\s:.-]*(19|20)\d{2}\b", " ", reste)
            reste = reste.strip().lstrip(":").strip()
            montant = montant_seul(reste)
            if montant is not None:
                return montant
            trouve = _MONTANT_CREDIBLE.search(_PARENTHESE.sub(" ", reste))
            if trouve:
                return parser_montant(trouve.group(1))
        # Le montant peut vivre sur la ligne suivante (libellé long).
        for suivante in lignes[rang + 1: rang + 3]:
            montant = montant_seul(sans_markdown(suivante))
            if montant is not None:
                return montant
    return None


def pourcentage(texte_sa: str, *ancres: str, fenetre: int = 60) -> float | None:
    """Taux qui suit une ancre (« Taux marginal d'imposition 30 % »). Un
    taux n'est pas un montant : il est à un ou deux chiffres et se
    reconnaît à son signe %."""
    for ancre in ancres:
        idx = texte_sa.find(sans_accents(ancre))
        if idx == -1:
            continue
        segment = texte_sa[idx + len(ancre): idx + len(ancre) + fenetre]
        trouve = re.search(rf"(\d{{1,3}}(?:,\d+)?){_CLASSE_ESPACES}*%", segment)
        if trouve:
            return parser_montant(trouve.group(1))
    return None


def valeur_apres_libelle(texte: str, *ancres: str) -> str | None:
    """Ce qui suit un libellé sur SA ligne (« Adresse : 18 rue ... »).
    L'ancre doit ouvrir la ligne : « adresse » au milieu d'une phrase
    n'introduit pas une adresse."""
    lignes = texte.splitlines()
    for ancre in ancres:
        cible = sans_accents(ancre)
        for ligne in lignes:
            nue = sans_markdown(ligne)
            if not sans_accents(nue).startswith(cible):
                continue
            valeur = nue[len(cible):].strip().lstrip(":").strip()
            if valeur:
                return valeur
    return None


def compact(valeur: str | None) -> str | None:
    """Identifiant rangé sans ses espaces de lecture (numéro fiscal à 13
    chiffres, référence de l'avis)."""
    if not valeur:
        return None
    return re.sub(r"\s", "", valeur) or None




# ---------------------------------------------------------------------------
# Moteur de lecture par ancres.
#
# C'est lui qui fait marcher les lecteurs sur des documents RÉELS : un
# papier n'écrit presque jamais « libellé: valeur » sur une seule ligne.
# Quatre mises en page sont traitées, chacune apprise sur une pièce qui
# rendait une valeur fausse (les commentaires en gardent la trace).
#
# Porté tel quel, commentaires compris : chaque garde y est une leçon
# payée sur pièce, et les réécrire de mémoire les reperdrait.
# ---------------------------------------------------------------------------

_SEPARATEUR_TABLEAU = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
# Emphase markdown : l'OCR met les valeurs en gras ("**Compte courant**").
_EMPHASE = re.compile(r"\*\*|__")


def _nettoyer_valeur(brut: str) -> str:
    """Valeur de cellule/ligne débarrassée de son habillage markdown."""
    return _EMPHASE.sub("", brut).strip().strip("|").strip()


def _cellules(ligne: str) -> list[str] | None:
    """Cellules d'une ligne de tableau markdown, None si la ligne n'en est pas une."""
    if ligne.count("|") < 2 or _SEPARATEUR_TABLEAU.match(ligne):
        return None
    brut = ligne.strip().strip("|")
    return [c.strip() for c in brut.split("|")]


def est_libelle(ligne: str, libelles_sa: set[str]) -> bool:
    """La ligne EST un libellé du document (égalité, pas inclusion).

    L'égalité et non l'inclusion : une vraie valeur peut contenir le mot d'un libellé
    ("Ingenieur informatique" contient "informatique"), elle n'est pas un libellé pour
    autant. On ne compare que la ligne entière, débarrassée de son habillage.
    """
    return sans_accents(_nettoyer_valeur(ligne)).strip(" :-.") in libelles_sa


def couper_au_libelle_suivant(reste: str, libelles_sa: set[str]) -> str:
    """Coupe le reste de ligne devant le libellé suivant, s'il y en a un.

    Une ligne porte souvent DEUX paires libellé/valeur : « Declarant 1 : M. Karim Benali
    Declarant 2 : Mme Sophie Benali », « Beneficiaire : Julien MERCIER - Entreprise :
    Capgemini ». Sans cette coupe, la première valeur avale la seconde paire (prénom
    « Karim Benali Declarant 2 : Sophie » sur le recueil que le client signe) et la
    seconde est perdue. Les deux moitiés de la doctrine tombent d'un coup.

    Conservateur par construction : on ne coupe QUE devant un libellé connu du document,
    en début de mot, et jamais en tête (sinon la valeur serait vide et l'appelant
    croirait l'ancre absente).
    """
    if not reste:
        return reste
    reste_sa = sans_accents(reste)
    coupe = len(reste)
    for libelle in libelles_sa:
        if not libelle:
            continue
        for m in re.finditer(rf"\b{re.escape(libelle)}\b", reste_sa):
            if 0 < m.start() < coupe:
                coupe = m.start()
    return reste[:coupe].rstrip(" \t:-.,;|")


# Lignes lues sous un libellé isolé avant d'abandonner. Une seule : au-delà,
# la valeur qu'on ramasserait appartient déjà au champ suivant.
_MAX_LIGNES_SOUS_ANCRE = 1


def valeur_apres_ancre(
    texte: str, ancres: list[str], libelles: list[str] | None = None,
) -> str | None:
    """Texte qui suit une `ancre` de libellé : reste de sa ligne, sinon lignes suivantes.

    Pour les documents en tableau (Kbis, offre de prêt, RIB, bulletin) où la valeur suit
    son libellé. Recherche insensible aux accents/casse ; rend la valeur dans sa casse
    d'origine. None si l'ancre est absente ou qu'aucune valeur ne suit. Conservateur :
    en cas de doute, l'appelant bascule sur l'IA.

    `libelles` : les libellés IMPRIMÉS sur ce type de document (pas seulement ceux qu'on
    cherche). Ils servent à deux choses, l'une comme l'autre indispensable sur une pièce
    réelle : ne jamais rendre une valeur qui est en fait le libellé d'à côté, et
    reconnaître la mise en page « bloc de libellés puis bloc de valeurs ». Par défaut,
    les ancres elles-mêmes.

    Quatre formes de mise en page, parce qu'un document réel n'écrit presque jamais
    "libellé: valeur" sur une seule ligne :
      - `libellé  valeur` : le reste de la ligne ;
      - `libellé` / ligne vide / `**valeur**` (markdown de l'OCR) : la ligne suivante,
        une ligne vide tolérée entre les deux ;
      - `| A | B |` / `| --- |` / `| a | b |` : la cellule de MÊME COLONNE en dessous.
        Sans cet appariement, "code banque" rendait l'en-tête d'à côté
        ("| CODE GUICHET | NUMÉRO DE COMPTE |") comme s'il s'agissait du numéro ;
      - deux colonnes que l'OCR met à plat : `Emploi` `Qualification` `Coefficient`,
        puis `Ingenieur informatique` `Cadre (position 2.2)` `130`. La valeur est à la
        MÊME PLACE dans le bloc de valeurs que le libellé dans le bloc de libellés.
        Sans cet appariement, le poste du salarié s'appelait "Qualification".
    """
    lignes = texte.splitlines()
    lignes_sa = [sans_accents(l) for l in lignes]
    ancres_sa = [sans_accents(a) for a in ancres]
    libelles_sa = {sans_accents(x).strip(" :-.") for x in (libelles if libelles is not None else ancres)}
    # Priorité à l'ORDRE DES ANCRES (la plus spécifique d'abord), pas à l'ordre des
    # lignes : "activite principale declaree" doit primer sur "activite principale".
    for ancre in ancres_sa:
        for i, ligne_sa in enumerate(lignes_sa):
            pos = ligne_sa.find(ancre)
            if pos == -1:
                continue
            # L'ancre n'est que le DÉBUT du libellé réellement écrit là ("intitule"
            # dans "INTITULÉ DU COMPTE") : le reste de la ligne est la fin du libellé,
            # pas la valeur. C'est ainsi qu'un compte s'est appelé "DU COMPTE".
            if any(a != ancre and a.startswith(ancre) and ligne_sa.find(a) == pos for a in ancres_sa):
                continue
            cellules = _cellules(lignes[i])
            if cellules is not None:
                # Un tableau markdown porte deux mises en page : clé/valeur sur la même
                # ligne (`| Nom | M. Bernard Lefevre |`, le cas le plus courant) ou
                # en-têtes puis valeurs sur la ligne du dessous (cartouche RIB). On
                # essaie la cellule d'à côté, puis celle du dessous - dans les deux cas
                # en refusant une cellule qui est elle-même un libellé.
                valeur = _valeur_meme_ligne(cellules, ancre, libelles_sa)
                if valeur:
                    return valeur
                valeur = _valeur_meme_colonne(lignes, lignes_sa, i, ancre)
                if valeur and not est_libelle(valeur, libelles_sa):
                    return valeur
                continue
            reste = lignes[i][pos + len(ancre):].lstrip(" \t:-.")
            reste = _nettoyer_valeur(couper_au_libelle_suivant(reste, libelles_sa))
            if reste and not est_libelle(reste, libelles_sa):
                return reste
            if reste:
                continue
            valeur = _valeur_en_dessous(lignes, i, libelles_sa)
            if valeur:
                return valeur
    return None


def _valeur_en_dessous(
    lignes: list[str], i: int, libelles_sa: set[str],
) -> str | None:
    """Valeur sous un libellé isolé : ligne suivante, ou place équivalente dans le bloc.

    Une seule ligne vide est franchie pour la forme simple : c'est la respiration du
    markdown entre un libellé et sa valeur, au-delà on ne lit plus la même chose.
    """
    # Bloc de libellés consécutifs (lignes vides ignorées) AUTOUR de l'ancre : le rang
    # de l'ancre dans ce bloc est ce qui donne la bonne valeur. Ne remonter que jusqu'au
    # premier non-libellé : au-delà on change de groupe visuel. Un bloc d'un seul
    # libellé, c'est la forme simple - la valeur est juste en dessous.
    avant: list[int] = []
    k = i - 1
    while k >= 0:
        if not lignes[k].strip() or _SEPARATEUR_TABLEAU.match(lignes[k]):
            k -= 1
            continue
        if not est_libelle(lignes[k], libelles_sa):
            break
        avant.append(k)
        k -= 1
    bloc: list[int] = list(reversed(avant))
    j = i
    while j < len(lignes):
        if not lignes[j].strip() or _SEPARATEUR_TABLEAU.match(lignes[j]):
            j += 1
            continue
        if not est_libelle(lignes[j], libelles_sa):
            break
        bloc.append(j)
        j += 1
    if len(bloc) > 1:
        # `j` est la première ligne de valeurs ; on prend celle de même rang que l'ancre.
        rang = bloc.index(i)
        valeurs: list[str] = []
        for k in range(j, len(lignes)):
            if not lignes[k].strip() or _SEPARATEUR_TABLEAU.match(lignes[k]):
                continue
            if est_libelle(lignes[k], libelles_sa):
                break  # le bloc de valeurs est fini, un autre bloc de libellés commence
            valeurs.append(_nettoyer_valeur(lignes[k]))
            if len(valeurs) > rang:
                break
        if len(valeurs) > rang and valeurs[rang]:
            return valeurs[rang]
        return None
    trouvees = 0
    for suivante in lignes[i + 1: i + 2 + _MAX_LIGNES_SOUS_ANCRE]:
        if not suivante.strip() or _SEPARATEUR_TABLEAU.match(suivante):
            continue
        # Sous un titre de section, la valeur est souvent la première LIGNE DE TABLEAU
        # (`| Nom | M. Bernard Lefevre |`) : on rend la cellule utile, pas la ligne
        # entière - sinon le propriétaire s'appelait "Nom | M. Bernard Lefevre".
        cellules = _cellules(suivante)
        if cellules is not None:
            utiles = [c for c in (_nettoyer_valeur(x) for x in cellules)
                      if c and not est_libelle(c, libelles_sa)]
            if utiles:
                return utiles[0]
            trouvees += 1
            if trouvees >= _MAX_LIGNES_SOUS_ANCRE:
                break
            continue
        valeur = _nettoyer_valeur(suivante)
        if valeur and not est_libelle(valeur, libelles_sa):
            return valeur
        trouvees += 1
        if trouvees >= _MAX_LIGNES_SOUS_ANCRE:
            break
    return None


def _valeur_meme_ligne(cellules: list[str], ancre: str, libelles_sa: set[str]) -> str | None:
    """Cellule à droite de celle qui porte l'ancre (tableau clé/valeur)."""
    colonne = next((k for k, c in enumerate(cellules) if ancre in sans_accents(c)), None)
    if colonne is None:
        return None
    for cellule in cellules[colonne + 1:]:
        valeur = _nettoyer_valeur(cellule)
        if not valeur:
            continue
        return None if est_libelle(valeur, libelles_sa) else valeur
    return None


def _valeur_meme_colonne(lignes: list[str], lignes_sa: list[str], i: int, ancre: str) -> str | None:
    """Cellule de la ligne de valeurs qui tombe sous la cellule portant l'ancre."""
    entetes = _cellules(lignes_sa[i])
    if entetes is None:
        return None
    colonne = next((k for k, c in enumerate(entetes) if ancre in c), None)
    if colonne is None:
        return None
    for suivante in lignes[i + 1: i + 4]:
        cellules = _cellules(suivante)
        if cellules is None:
            continue
        if colonne < len(cellules):
            valeur = _nettoyer_valeur(cellules[colonne])
            return valeur or None
        return None
    return None
