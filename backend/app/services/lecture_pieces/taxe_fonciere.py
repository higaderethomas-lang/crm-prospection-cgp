"""Lecture déterministe d'un avis de taxe foncière.

La logique et les ancres ont été éprouvées sur des avis réels ; le schéma
rendu ici est aussi celui que l'IA remplit
quand la règle ne conclut pas, pour que les deux chemins produisent des
clés identiques.

Doctrine : **la règle d'abord, l'IA seulement si elle
ne conclut pas**. Sur un chiffre, une regex ancrée sur un libellé imprimé
est plus sûre qu'un modèle qui recopie.
"""

import re

from pydantic import BaseModel

from app.services.lecture_pieces.communs import (
    _MONTANT_CREDIBLE,
    parser_montant,
    sans_accents,
    valeur_apres_ancre,
)


class ChampsTaxeFonciere(BaseModel):
    """Ce qu'on lit d'un avis de taxe foncière.

    Sert deux fois : sortie de la règle, et schéma de l'extraction IA (il
    EST le prompt). Tout est optionnel : une lecture partielle
    vaut mieux qu'un refus, sauf le montant qui commande la conclusion.
    """

    montant_total: str | None = None
    annee: str | None = None
    adresse_bien: str | None = None
    commune: str | None = None
    nature_locaux: str | None = None
    valeur_locative: str | None = None


# Libellés IMPRIMÉS sur un avis, pas seulement ceux qu'on cherche : les
# voisins comptent autant, ce sont eux qui empêchent de rendre le libellé
# d'à côté en guise de valeur (`valeur_apres_ancre`).
_LIBELLES_TAXE = [
    "proprietaire", "titulaire du bien", "au nom de", "nom", "prenom",
    "nom et prenom",
    "adresse du bien impose", "adresse du bien", "adresse de l'immeuble",
    "situation du bien", "designation de la propriete", "nature des locaux",
    "nature du local", "nature de la propriete", "annee d'imposition",
    "valeur locative cadastrale (base)", "valeur locative cadastrale",
    "valeur locative", "commune de situation", "montant de la taxe",
    "total a payer", "net a payer", "section cadastrale",
    "reference de l'avis", "date limite de paiement", "base d'imposition",
    "taxe fonciere", "taxe d'enlevement des ordures menageres",
]


# UNE ADRESSE POSTALE N'EST PAS UN MONTANT. La
# notice « pour le montant de votre impôt : » renvoie à l'adresse du centre
# des impôts fonciers, et sa boîte postale « CS 40712 » sortait comme montant
# de la taxe. Le numéro d'une boîte postale (CS, BP, TSA) et le code postal
# d'une ligne CEDEX s'effacent de la fenêtre, lus un peu au-delà d'elle : la
# fenêtre coupait la ligne entre le code postal et « CEDEX ».
_ADRESSE_POSTALE = re.compile(
    r"\b(?:cs|bp|tsa)\s*\d+\b|\b\d{5}\s+(?=[a-z][a-z' -]*\bcedex\b)"
)

# LE MONTANT AVANT SON LIBELLÉ, ET LE BLOC DES CONTACTS. L'avis de la DGFiP imprime « 1711,00 €
# Montant de vos taxes foncières » : le montant PRÉCÈDE le libellé. Et son
# cadre « Vos contacts » écrit « pour le montant de votre impôt : » au-dessus
# de l'adresse du centre (« B P 30413 ») : 30 413 EUR étaient lus pour la
# taxe au lieu de 1 711. Une ligne de contact n'est pas une rubrique chiffrée :
# elle est retirée avant la lecture.
_MONTANT_AVANT_SON_LIBELLE = re.compile(
    r"(\d{1,3}(?:[ \u00a0\u202f.]?\d{3})*,\d{2})\s*(?:€|eur)\s*montant de vos taxes foncieres"
)
_LIGNE_DE_CONTACT = re.compile(r"^\W*pour (?:le|la|toute)\b[^\n]*:\s*$", re.M)


def _montant_euros(texte_sa: str, *ancres: str, fenetre: int = 90) -> float | None:
    """Montant en euros qui suit l'une des ancres, essayées DANS L'ORDRE.

    Plusieurs ancres plutôt qu'un chaînage par `or` : un montant nul est
    falsy en Python, et `0.0 or autre_ancre` faisait disparaître les zéros
    légitimes.
    """
    for ancre in ancres:
        idx = texte_sa.find(sans_accents(ancre))
        if idx == -1:
            continue
        segment = _ADRESSE_POSTALE.sub(
            lambda m: " " * len(m.group(0)),
            texte_sa[idx + len(ancre): idx + len(ancre) + fenetre + 60],
        )[:fenetre]
        # Une date n'est pas un montant, et ce qu'une parenthèse contient
        # précise le LIBELLÉ : « (année 2025) | 1 420,00 » rendait 2025.
        segment = re.sub(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", " ", segment)
        segment = re.sub(r"\([^)]{0,40}\)", " ", segment)
        trouve = _MONTANT_CREDIBLE.search(segment)
        if trouve:
            valeur = parser_montant(trouve.group(1))
            if valeur is not None:
                return valeur
    return None


def _texte(valeur: float | None) -> str | None:
    """Montant en texte entier, la forme que le bilan stocke."""
    return None if valeur is None else str(int(round(valeur)))


def lire_taxe_fonciere(texte: str) -> ChampsTaxeFonciere | None:
    """Les champs d'un avis de taxe foncière, ou None si la règle ne
    conclut pas.

    None dès que le MONTANT manque : c'est la seule valeur qui compte pour
    le bilan (elle y est une charge annuelle), et une lecture qui ne le
    trouve pas n'a pas lu un avis de taxe foncière. L'appelant passe alors
    la main à l'IA.
    """
    if not texte or not texte.strip():
        return None
    t = sans_accents(texte)
    avant = _MONTANT_AVANT_SON_LIBELLE.search(t)
    t = _LIGNE_DE_CONTACT.sub("", t)
    # « Montant de votre impôt », « Montant à payer », « Somme à prélever » :
    # les autres façons dont l'avis nomme la taxe ;
    # sans elles, l'avis entier partait à l'IA.
    montant = parser_montant(avant.group(1)) if avant else None
    if montant is None:
        montant = _montant_euros(
            t, "montant de vos taxes foncieres", "montant de la taxe",
            "total a payer", "net a payer", "montant de votre impot",
            "montant a payer", "somme a prelever",
        )
    if montant is None:
        return None

    # L'année est un millésime : sans la borne, le « 1711 » de
    # « Taxes foncières / 1711,00 € » sortait pour l'année. Elle se lit aussi
    # AVANT le titre : « AVIS D'IMPÔT 2025 / TAXES FONCIÈRES ».
    annee = None
    trouve = (
        re.search(r"taxe(?:s)? fonciere(?:s)?\D{0,12}((?:19|20)\d{2})\b", t)
        or re.search(r"annee\D{0,6}((?:19|20)\d{2})\b", t)
        or re.search(
            r"avis d'impot\s+((?:19|20)\d{2})\b\W{0,6}taxe(?:s)? fonciere", t
        )
    )
    if trouve:
        annee = trouve.group(1)

    return ChampsTaxeFonciere(
        montant_total=_texte(montant),
        annee=annee,
        adresse_bien=valeur_apres_ancre(
            texte,
            [
                "adresse du bien impose", "adresse du bien",
                "adresse de l'immeuble", "situation du bien",
                "designation de la propriete",
            ],
            libelles=_LIBELLES_TAXE,
        ),
        commune=valeur_apres_ancre(
            texte, ["commune de situation"], libelles=_LIBELLES_TAXE
        ),
        nature_locaux=valeur_apres_ancre(
            texte,
            ["nature des locaux", "nature du local", "nature de la propriete"],
            libelles=_LIBELLES_TAXE,
        ),
        valeur_locative=_texte(
            _montant_euros(t, "valeur locative cadastrale", "valeur locative")
        ),
    )
