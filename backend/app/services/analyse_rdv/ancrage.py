"""Les gardes déterministes de l'analyse de rendez-vous : un chiffre n'est posé que s'il
est DIT, dans la phrase du client que le modèle cite.

Doctrine : aucun chiffre ne vient d'un modèle. Une ligne dont la phrase est retrouvée
garde les chiffres que la phrase dit et perd les autres ; une phrase introuvable
(reformulée, inventée) ne prouve rien, la ligne reste sans ses chiffres ; une ligne sans
phrase passe comme avant (compatibilité avec un extracteur qui n'en rend pas).
"""

from __future__ import annotations

import re
import unicodedata

from app.services.texte.fausses_contradictions import chiffres_de_telephone, nombre
from app.services.texte.verif_nombres import nombres_de_la_prose

# --- Retrouver une phrase dans le transcript --------------------------------------------

# Une ligne qui n'est qu'un horodatage et le nom de celui qui parle (un à quatre mots) :
# « 00:13:37 Prénom NOM », « [00:13] Speaker 3 : ».
_EN_TETE_DE_TOUR = re.compile(
    r"^[ \t]*\[?\d{1,2}:\d{2}(?::\d{2})?\]?[ \t]+\S+(?:[ \t]+\S+){0,3}[ \t]*:?[ \t]*$",
    re.MULTILINE,
)
# Les coupures qu'un modèle pose dans une citation qu'il abrège : « deux enfants [...] les
# deux à charge ». Chaque morceau reste mot pour mot ; seule la coupure est de lui.
_COUPURE = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]|\.\.\.|…")


def forme_texte(texte: str | None) -> str:
    """Minuscules, sans accents, sans ponctuation, espaces compressés ; ligatures défaites
    (NFKD : « ﬁls » d'un PDF redevient « fils ») et en-têtes de tour retirés (laissés
    dans le texte, ils coupaient en deux toute phrase dite à cheval
    sur deux tours)."""
    texte = _EN_TETE_DE_TOUR.sub(" ", texte or "")
    plat = "".join(
        c for c in unicodedata.normalize("NFKD", texte) if unicodedata.category(c) != "Mn"
    )
    garde = "".join(c if c.isalnum() else " " for c in plat.lower())
    return " ".join(garde.split())


def citation_retrouvee(citation: str | None, transcript_normalise: str) -> bool:
    """La phrase citée est-elle DANS le transcript (déjà passé par `forme_texte`) ? Faux
    pour une citation vide. Une citation abrégée par « [...] » se retrouve morceau par
    morceau, dans l'ordre (mesuré sur un appel réel)."""
    morceaux = [m for m in (forme_texte(x) for x in _COUPURE.split(citation or "")) if m]
    if not morceaux:
        return False
    # Bornes de mot : « j ai 15 » ne se retrouve pas dans « j ai 150 000 ».
    texte = f" {transcript_normalise} "
    position = 0
    for morceau in morceaux:
        trouve = texte.find(f" {morceau} ", position)
        if trouve < 0:
            return False
        position = trouve + len(morceau) + 1
    return True


# --- Les nombres qu'une phrase dit ------------------------------------------------------

_MILLION = re.compile(r"(\d+(?:[.,]\d+)?)\s*millions?\b", re.IGNORECASE)


def millions_ecrits(texte: str | None) -> set[float]:
    """« 1,2 million », « 300 millions » -> 1 200 000, 300 000 000 (le VERIF des nombres
    les lit 1,2 et 300)."""
    return {round(float(brut.replace(",", ".")) * 1_000_000, 2) for brut in _MILLION.findall(texte or "")}


def nombres_dits(texte: str | None) -> set[float]:
    """Les nombres qu'une phrase DIT : en chiffres, en toutes lettres, et « 1,2 million »
    (le VERIF des nombres, plus le million que le patrimoine dit tout le temps)."""
    return set(nombres_de_la_prose(texte or "")) | millions_ecrits(texte)


_PETITS_NOMBRES = {
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
    "huit": 8, "neuf": 9, "dix": 10,
}


def nombres_de_compte(texte: str | None) -> set[float]:
    """`nombres_dits`, plus les petits nombres en lettres et « et demie ». Pour un COMPTE
    seulement (personnes à charge, parts fiscales), jamais pour un montant."""
    dits = set(nombres_dits(texte))
    mots = forme_texte(texte).split()
    dits.update(float(_PETITS_NOMBRES[m]) for m in mots if m in _PETITS_NOMBRES)
    # « Pas d'enfant à charge », « aucune personne » : un compte de zéro est dit.
    if {"zero", "aucun", "aucune"} & set(mots) or re.search(r"\bpas d", " ".join(mots)):
        dits.add(0.0)
    if "et demie" in " ".join(mots):
        dits |= {n + 0.5 for n in list(dits)}
    return dits


def _dit(valeur: float, dits: set[float]) -> bool:
    return round(float(valeur), 2) in dits


# --- Les dates ---------------------------------------------------------------------------

_MOIS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}


def _parties_de_date(valeur) -> tuple[str, str | None, str | None] | None:
    """(année, mois, jour) d'une date JJ/MM/AAAA, AAAA-MM-JJ ou AAAA ; None sinon."""
    texte = str(valeur).strip()
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", texte):
        return m[3], m[2], m[1]
    if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", texte):
        return m[1], m[2], m[3]
    if re.fullmatch(r"\d{4}", texte):
        return texte, None, None
    return None


def annee_dite(valeur, citation: str) -> str | None:
    """La date d'une ligne ramenée à ce que la phrase dit : l'année doit être dite, sinon
    rien ; le jour et le mois ne restent que si la phrase porte le jour. « Ouverte en
    2009 » ne devient jamais le 1er janvier 2009."""
    parties = _parties_de_date(valeur)
    if parties is None:
        return None
    annee, _mois, jour = parties
    dits = nombres_dits(citation)
    if float(annee) not in dits:
        return None
    return str(valeur).strip() if jour and float(int(jour)) in dits else annee


def date_complete_dite(valeur, citation: str) -> bool:
    """Le jour, le mois et l'année sont-ils DITS ? Une date de naissance est un jour ou
    rien : « né en 1975 » reste un âge à demander, jamais le 1er janvier 1975."""
    parties = _parties_de_date(valeur)
    if parties is None or parties[1] is None:
        return False
    annee, mois, jour = parties
    dits = nombres_dits(citation)
    mots = forme_texte(citation).split()
    jours_dits = dits | ({1.0} if {"premier", "1er"} & set(mots) else set())
    mois_dits = {_MOIS[m] for m in mots if m in _MOIS} | {int(n) for n in dits if n == int(n) and 1 <= n <= 12}
    return (
        float(annee) in dits
        and float(int(jour)) in jours_dits
        and int(mois) in mois_dits
    )


# --- Les lignes du patrimoine oral --------------------------------------------------------

# Ce qui dit qu'une somme RESTE due. Sans l'un de ces mots, un montant de prêt est ce qui a
# été emprunté, pas ce qui reste.
_RESTE_DU = (
    "reste", "restant", "restent", "doit encore", "dois encore", "doivent encore",
    "devez encore", "doit plus", "devons encore", "crd",
)
# Une phrase se coupe en propositions à sa ponctuation et à ses « et », « mais ».
_PROPOSITIONS = re.compile(r"[,;.:!?]|\bet\b|\bmais\b|\bpuis\b", re.IGNORECASE)
# Une part détenue se dit en fraction autant qu'en pourcentage ; ces mots-là n'autorisent
# jamais un montant.
_FRACTIONS = (("trois quarts", 75.0), ("moitie", 50.0), ("quart", 25.0))

_MONTANTS_LIGNE = ("encours", "valeur", "creditRestant", "loyerMensuel", "capitalRestant",
                   "mensualite", "valorisation")
_CAPITAUX_RESTANTS = ("creditRestant", "capitalRestant")
_DATES_LIGNE = ("dateOuverture", "echeanceFin")


def _naissance_dite(valeur: str, citation: str) -> str | None:
    """La date de naissance complète JJ/MM/AAAA quand le client
    la dit (jour, mois ET année, `date_complete_dite`), sinon l'année seule si elle est dite.
    « Damien, 14 ans, né en 2010 » ne garde jamais un « 14/03/2010 » au mois inventé."""
    parties = _parties_de_date(valeur)
    if parties is None or float(parties[0]) not in nombres_dits(citation):
        return None
    if parties[1] is not None and date_complete_dite(valeur, citation):
        return valeur
    return parties[0]


def _fractions_dites(citation_normalisee: str) -> set[float]:
    dites: set[float] = set()
    reste = citation_normalisee
    for mots, valeur in _FRACTIONS:
        if mots in reste:
            dites.add(valeur)
            reste = reste.replace(mots, " ")
    return dites


def _montants_empruntes(citation: str) -> set[float]:
    """Les montants des propositions qui disent un EMPRUNT sans dire ce qui reste
    (« on avait emprunté 300 000 euros »)."""
    empruntes: set[float] = set()
    for proposition in _PROPOSITIONS.split(citation):
        forme = forme_texte(proposition)
        if "emprunt" in forme and not any(m in forme for m in _RESTE_DU):
            empruntes |= nombres_dits(proposition)
    return empruntes


def _capital_restant_dit(valeur: float, citation: str) -> bool:
    """Le capital restant dû n'est gardé que s'il est dit COMME TEL (sinon
    « on avait emprunté 300 000 euros » rendait 300 000 en capital restant dû, la même
    somme recopiée dans le champ qui dit la dette d'aujourd'hui) : un mot du reste
    (« reste », « restant », « doit encore ») et un montant autre que l'emprunté."""
    forme = forme_texte(citation)
    if not any(m in forme for m in _RESTE_DU):
        return False
    return not _dit(valeur, _montants_empruntes(citation))


def _nombre_de_parts(parts) -> float | None:
    if isinstance(parts, bool) or parts is None:
        return None
    if isinstance(parts, (int, float)):
        return float(parts)
    trouve = re.search(r"\d+(?:[.,]\d+)?", str(parts))
    return float(trouve.group(0).replace(",", ".")) if trouve else None


def ancrer_ligne(item, transcript_normalise: str) -> None:
    """Un chiffre de la ligne n'est gardé que si la phrase du client le DIT.

    - phrase retrouvée : chaque chiffre absent de la phrase tombe, la ligne reste ; un
      loyer qui vaut 12 fois un nombre dit est un loyer annuel (le modèle a multiplié) ;
      un capital restant dû exige « reste », « restant » ou « doit encore » et un
      montant autre que l'emprunté ; une année de naissance doit être dite ;
    - phrase introuvable : elle ne prouve rien, la phrase et tous les chiffres tombent,
      la ligne reste (qu'un PEA existe se relit) ;
    - aucune phrase : la ligne passe comme avant.
    """
    citation = (getattr(item, "citation", None) or "").strip()
    if not citation:
        item.citation = None
        return
    champs = type(item).model_fields
    chiffres = [c for c in (*_MONTANTS_LIGNE, *_DATES_LIGNE, "parts", "anneeNaissance") if c in champs]
    if not citation_retrouvee(citation, transcript_normalise):
        item.citation = None
        for champ in chiffres:
            setattr(item, champ, None)
        return
    item.citation = citation
    dits = nombres_dits(citation)
    for champ in chiffres:
        valeur = getattr(item, champ)
        if valeur is None:
            continue
        if champ in _DATES_LIGNE:
            setattr(item, champ, annee_dite(valeur, citation))
            continue
        if champ == "anneeNaissance":
            setattr(item, champ, _naissance_dite(str(valeur).strip(), citation))
            continue
        if champ == "parts":
            part = _nombre_de_parts(valeur)
            if part is not None and not (
                _dit(part, dits) or _dit(part, _fractions_dites(forme_texte(citation)))
            ):
                item.parts = None
            continue
        if not _dit(valeur, dits):
            if champ == "loyerMensuel" and _dit(float(valeur) / 12, dits):
                # Le modèle a fait la multiplication lui-même : la valeur est annuelle,
                # le code la ramène au mois (`application._mensualiser`).
                item.periodicite = "annuel"
                continue
            setattr(item, champ, None)
            continue
        if champ in _CAPITAUX_RESTANTS and not _capital_restant_dit(float(valeur), citation):
            setattr(item, champ, None)


# CE QU'IL DÉTIENT, À LA PREMIÈRE PERSONNE, sur la phrase mise à plat (`forme_texte`).
_DETENTION_DITE = re.compile(
    r"\b(?:j ?ai|nous avons|on a|je dispose|nous disposons|on dispose|je possede|nous possedons"
    r"|on possede|je detiens|nous detenons|on detient|il y a|il reste|dessus)\b"
)
# CE QU'IL MET DE CÔTÉ POUR UN PROJET.
_RESERVE_DITE = re.compile(
    r"\b(?:garder|garde|gardons|gardez|conserver|conserve|conservons|mettre de cote|mets de cote"
    r"|met de cote|mis de cote|mettons de cote|prevoir|prevois|prevoyons|prevu|reserver|reserve"
    r"|reservons|provisionner|provisionne|bloquer)\b"
)


def _somme_reservee(placement) -> bool:
    """Un montant réservé à un projet n'est jamais une ligne d'avoir, quel que soit son
    type (sinon « J'ai 40 000 euros sur mon livret A et je souhaite garder
    60 000 euros pour les travaux » rendait le livret A ET une ligne de 60 000 €). Seule la
    proposition qui porte le montant de la ligne la juge."""
    propositions = [p for p in _PROPOSITIONS.split(placement.citation or "") if p.strip()]
    if placement.encours is not None:
        portees = [p for p in propositions if _dit(placement.encours, nombres_dits(p))]
    else:
        portees = [placement.citation or ""]
    for proposition in portees:
        forme = forme_texte(proposition)
        if not _RESERVE_DITE.search(forme):
            continue
        if _DETENTION_DITE.search(forme) or re.search(r"\bsur (?:mon|ma|mes|notre|nos)\b", forme):
            continue
        return True
    return False


def sans_les_sommes_voulues(placements: list) -> list:
    """Une somme qu'il veut garder, placer ou mettre de côté n'est pas un avoir.

    Une ligne réservée à un projet
    tombe ; une ligne sans type d'épargne ni établissement dont la phrase ne dit pas que
    le client DÉTIENT la somme est un besoin, jamais un avoir. Une ligne sans phrase passe
    comme avant (rien à relire)."""

    def voulue(placement) -> bool:
        if not (placement.citation or "").strip():
            return False
        if _somme_reservee(placement):
            return True
        if (placement.type or "Autre") != "Autre" or (placement.etablissement or "").strip():
            return False
        return _DETENTION_DITE.search(forme_texte(placement.citation)) is None

    return [p for p in placements if not voulue(p)]


# --- Les valeurs scalaires --------------------------------------------------------------

_COMPTES = ("nbParts", "nbPartsSaisi", "personnesACharge")


def scalaire_dit(cle: str, genre: str, valeur, periodicite: str | None, citation: str | None):
    """(valeur, périodicité) si la phrase du client porte le chiffre ; None sinon.

    Sans phrase, rien à confronter : la valeur passe. Avec une phrase :
    - un montant doit y être dit ; un montant annuel peut valoir 12 fois un nombre dit
      (le modèle a multiplié lui-même : la valeur est déjà annuelle, plus de conversion) ;
    - un code postal, un nombre de parts, des personnes à charge : le nombre est dit ;
    - une date de naissance : jour, mois et année dits.
    """
    if not citation:
        return valeur, periodicite
    if cle.endswith("dateNaissance"):
        return (valeur, periodicite) if date_complete_dite(valeur, citation) else None
    if genre in ("montant", "montant_annuel", "montant_mensuel"):
        montant = nombre(valeur)
        if montant is None:
            return valeur, periodicite
        dits = nombres_dits(citation)
        if _dit(montant, dits):
            return valeur, periodicite
        if genre == "montant_annuel" and _dit(montant / 12, dits):
            return valeur, None
        return None
    if cle == "codePostal":
        chiffres = "".join(c for c in str(valeur) if c.isdigit())
        entiers = {int(n) for n in nombres_dits(citation) if float(n).is_integer()}
        return (valeur, periodicite) if chiffres and int(chiffres) in entiers else None
    if cle in _COMPTES:
        compte = _nombre_de_parts(valeur)
        if compte is None:
            return valeur, periodicite
        return (valeur, periodicite) if _dit(compte, nombres_de_compte(citation)) else None
    return valeur, periodicite


# --- Les coordonnées d'un autre que le client -------------------------------------------

# Un tiers nommé dans la phrase : la coordonnée est peut-être la sienne. Les proches du
# foyer aussi (« le mail de ma femme ») : leurs coordonnées ne sont pas celles du client.
_UN_TIERS = (
    "notaire", "assureur", "assurance", "cabinet", "conseiller", "conseillere", "secretariat",
    "standard", "service", "agence", "banque", "banquier", "comptable", "avocat", "expert",
    "gestionnaire", "courtier", "assistante", "accueil", "societe", "entreprise", "bureau",
    "ma femme", "mon mari", "mon epouse", "mon epoux", "ma compagne", "mon compagnon",
    "ma conjointe", "mon conjoint", "mon fils", "ma fille", "mes enfants", "ma mere",
    "mon pere", "notre", "nos", "votre", "vos", "son", "sa", "ses",
)
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_RE_TEL = re.compile(r"(?:(?:\+33|0)\s?[1-9])(?:[\s.-]?\d{2}){4}")


def sans_coordonnees_de_tiers(
    champs: dict, telephones_exclus: set[str], emails_exclus: set[str]
) -> None:
    """Retire un téléphone ou un e-mail qui est celui du conseiller ou du cabinet, ou
    dont la phrase nomme un tiers (« le numéro de mon comptable »).

    Sans ce tri, la fiche du client recevrait l'adresse du cabinet. Un téléphone se compare
    sur ses neuf derniers chiffres, un e-mail à la casse près. Le tiers ne se cherche que
    pour le client (`personne1`) : la phrase du conjoint le nomme forcément. `champs` est
    muté.
    """
    numeros = {chiffres_de_telephone(t) for t in telephones_exclus if chiffres_de_telephone(t)}
    adresses = {e.strip().lower() for e in emails_exclus if e and e.strip()}
    for cle in [c for c in champs if c.endswith((".telephone", ".email")) or c in ("telephone", "email")]:
        valeur = str(champs[cle].get("valeur") or "")
        if cle.endswith("email"):
            du_cabinet = valeur.strip().lower() in adresses
        else:
            du_cabinet = chiffres_de_telephone(valeur) in numeros
        tiers = False
        citation = champs[cle].get("citation")
        if citation and cle.startswith("personne1."):
            contexte = f" {forme_texte(_RE_TEL.sub(' ', _RE_EMAIL.sub(' ', citation)))} "
            tiers = any(f" {m} " in contexte for m in _UN_TIERS)
        if du_cabinet or tiers:
            champs.pop(cle)
