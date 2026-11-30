"""Lecture d'un avis d'impôt sur le revenu.

Ce module porte les trois choses de l'avis :

1. `ChampsAvis`, le schéma des 34 champs. **Le schéma EST le prompt** :
   les `description` des `Field` sont
   injectées telles quelles dans la consigne envoyée au modèle par
   `mistral_ocr.ClientMistral.extraire`. Les écrire, c'est écrire le
   prompt ; les relâcher, c'est relâcher l'extraction.
2. `lire_avis_imposition`, la lecture DÉTERMINISTE : regex sur la couche
   texte du PDF, zéro réseau. Elle passe la PREMIÈRE ; l'IA ne prend la main que
   si elle ne conclut pas.
3. `propositions_avis`, la traduction des champs lus en propositions du
   bilan : la clé est le champ VISÉ, dot-path `FicheData` pour une cible
   (le CGP accepte champ par champ), nom métier pour une simple
   information.

Ce que la règle sait lire : un avis natif d'impots.gouv.fr, où chaque
rubrique ouvre sa ligne et porte son montant à droite, et le markdown
d'un OCR, où elle porte son montant dans la cellule voisine.

Le plafond d'épargne retraite (le champ le plus actionnable de l'avis)
n'est pas seulement extrait : il sort en proposition et la fiche lui donne
une carte.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

from app.services.lecture_pieces.communs import (  # noqa: F401
    _CLASSE_ESPACES,
    _DATE_QUELCONQUE,
    _ESPACES,
    _MILLESIME,
    _MONTANT_CREDIBLE,
    _NOMBRE_QUELCONQUE,
    _PARENTHESE,
    compact as _compact,
    montant_de_rubrique as _montant_de_rubrique,
    montant_de_rubrique_une_ancre as _montant_de_rubrique_une_ancre,
    montant_seul as _montant_seul,
    parser_date_fr,
    parser_montant,
    pourcentage as _pourcentage,
    premier_montant as _premier_montant,
    premier_nombre as _premier_nombre,
    sans_accents,
    sans_markdown as _sans_markdown,
    valeur_apres_libelle as _valeur_apres_libelle,
)


# ---------------------------------------------------------------------------
# Le schéma - qui EST le prompt de l'extraction IA.
# ---------------------------------------------------------------------------


class Declarant(BaseModel):
    nom: str | None = Field(None, description="Nom du déclarant")
    prenom: str | None = Field(None, description="Prénom du déclarant")
    numero_fiscal: str | None = Field(
        None,
        description="Numéro fiscal (SPI) du déclarant : 13 chiffres, en haut de l'avis",
    )
    # L'avis porte la date de naissance de chaque déclarant : elle identifie
    # le foyer et se recoupe avec la pièce d'identité (un désaccord devient
    # un arbitrage pour le CGP, pas une écriture silencieuse).
    date_naissance: str | None = Field(
        None,
        description="Date de naissance du déclarant au format AAAA-MM-JJ, si elle figure",
    )


class ChampsAvis(BaseModel):
    """Schéma d'annotation d'un avis d'impôt sur le revenu.

    Tous les montants sont en euros, sans séparateur de milliers, avec un
    point comme séparateur décimal.
    """

    annee_revenus: int | None = Field(
        None, description="Année des revenus concernés (ex : 2024)"
    )
    reference_avis: str | None = Field(
        None, description="Numéro de l'avis / référence de l'avis d'imposition"
    )
    date_etablissement: str | None = Field(
        None,
        description="Date de mise en recouvrement / d'établissement de l'avis "
        "au format AAAA-MM-JJ",
    )
    situation_familiale: str | None = Field(
        None,
        description="Situation de famille du foyer, en un seul mot parmi : "
        "celibataire, marie, pacse, divorce, veuf",
    )
    declarant_1: Declarant | None = Field(None, description="Premier déclarant")
    declarant_2: Declarant | None = Field(
        None, description="Second déclarant, s'il existe"
    )
    adresse: str | None = Field(
        None, description="Adresse du foyer fiscal au 1er janvier"
    )
    nombre_parts: float | None = Field(
        None, description="Nombre de parts fiscales du foyer"
    )
    nombre_personnes_a_charge: int | None = Field(
        None, description="Nombre de personnes à charge du foyer fiscal"
    )
    revenu_fiscal_reference: float | None = Field(
        None, description="Revenu fiscal de référence en euros"
    )
    revenu_brut_global: float | None = Field(
        None, description="Revenu brut global en euros"
    )
    revenu_imposable: float | None = Field(
        None,
        description="Revenu net imposable en euros (après abattements et "
        "déductions, distinct du revenu brut global et du revenu fiscal de "
        "référence)",
    )
    impot_net: float | None = Field(
        None, description="Impôt sur le revenu net en euros"
    )
    taux_marginal_imposition: float | None = Field(
        None,
        description="Taux marginal d'imposition (TMI) en pourcentage, s'il "
        "figure (ex : 30 pour 30%)",
    )
    taux_prelevement_source: float | None = Field(
        None,
        description="Taux de prélèvement à la source du foyer en pourcentage, "
        "s'il figure",
    )
    plus_values: float | None = Field(
        None,
        description="Plus-values (mobilières ou immobilières) imposées en "
        "euros, si elles figurent",
    )
    salaires_declarant_1: float | None = Field(
        None, description="Salaires et assimilés du déclarant 1 en euros"
    )
    salaires_declarant_2: float | None = Field(
        None, description="Salaires et assimilés du déclarant 2 en euros"
    )
    pensions_retraites: float | None = Field(
        None,
        description="TOTAL des pensions, retraites et rentes du FOYER en "
        "euros, montant DÉCLARÉ avant l'abattement de 10 % (retenir la ligne "
        "brute, pas le net après abattement) ; si l'avis les détaille par "
        "déclarant, additionner les deux",
    )
    revenus_fonciers_nets: float | None = Field(
        None, description="Revenus fonciers nets en euros"
    )
    revenus_capitaux_mobiliers: float | None = Field(
        None, description="Revenus de capitaux mobiliers en euros"
    )
    bic_bnc_ba: float | None = Field(
        None, description="Total des revenus BIC, BNC et BA en euros"
    )
    impot_ifi: float | None = Field(
        None,
        description="Montant de l'impôt sur la fortune immobilière (IFI) en "
        "euros, s'il figure sur l'avis (avis d'IFI ou ligne IFI d'un avis "
        "d'impôt).",
    )
    # --- Ce que l'avis porte et que personne ne relevait -------------------
    # Le plafond d'épargne retraite est la donnée la plus directement
    # actionnable de l'avis pour un conseiller : il chiffre ce que le client
    # peut verser sur un PER en le déduisant de son revenu imposable. Il
    # figure en dernière page.
    plafond_epargne_retraite: float | None = Field(
        None,
        description="Plafond d'épargne retraite disponible en euros (rubrique "
        "'Plafond épargne retraite' en fin d'avis) : total pour le foyer, ou "
        "celui du déclarant 1 si l'avis les détaille séparément",
    )
    plafond_epargne_retraite_declarant_2: float | None = Field(
        None,
        description="Plafond d'épargne retraite du déclarant 2 en euros, si "
        "l'avis distingue les deux déclarants",
    )
    # Le même plafond, détaillé par année de la carte
    # « Plafond d'épargne retraite » de la fiche (`plafonds_par_annee`). Lu
    # par la règle seulement, jamais demandé au modèle (hors du schéma).
    plafond_epargne_retraite_par_annee: SkipJsonSchema[dict[str, float] | None] = None
    plafond_epargne_retraite_par_annee_declarant_2: SkipJsonSchema[dict[str, float] | None] = None
    pensions_alimentaires_versees: float | None = Field(
        None,
        description="Pensions alimentaires versées et déduites du revenu en "
        "euros (charge récurrente du foyer)",
    )
    pensions_alimentaires_percues: float | None = Field(
        None, description="Pensions alimentaires perçues et déclarées en euros"
    )
    deficit_foncier: float | None = Field(
        None,
        description="Déficit foncier de l'année ou déficit reportable en "
        "euros, s'il figure (montant positif)",
    )
    revenus_etrangers: float | None = Field(
        None,
        description="Revenus de source étrangère déclarés en euros, s'ils figurent",
    )
    prelevements_sociaux: float | None = Field(
        None,
        description="Montant des prélèvements sociaux en euros (CSG, CRDS, "
        "prélèvement de solidarité), s'il figure",
    )
    reductions_credits_impot: float | None = Field(
        None,
        description="Total des réductions et crédits d'impôt en euros "
        "(dispositifs immobiliers, dons, emploi à domicile, garde "
        "d'enfants...)",
    )

    @model_validator(mode="before")
    @classmethod
    def _tolerer_les_montants_ecrits(cls, valeurs):
        """Un modèle rend parfois « 62 400,00 € » là où le schéma attend un
        nombre. Le refuser ferait échouer l'extraction ENTIÈRE sur un seul
        champ mal formé : on le parse comme la règle déterministe le fait,
        et ce qui reste illisible vaut null (jamais une supposition)."""
        if not isinstance(valeurs, dict):
            return valeurs
        propres = dict(valeurs)
        for nom in ("nombre_parts", "nombre_personnes_a_charge", "annee_revenus",
                    *_CHAMPS_MONTANT):
            valeur = propres.get(nom)
            if isinstance(valeur, str):
                propres[nom] = parser_montant(valeur)
        return propres


_CHAMPS_MONTANT = (
    "revenu_fiscal_reference", "revenu_brut_global", "revenu_imposable",
    "impot_net", "taux_marginal_imposition", "taux_prelevement_source",
    "plus_values", "salaires_declarant_1", "salaires_declarant_2",
    "pensions_retraites", "revenus_fonciers_nets",
    "revenus_capitaux_mobiliers", "bic_bnc_ba", "impot_ifi",
    "plafond_epargne_retraite", "plafond_epargne_retraite_declarant_2",
    "pensions_alimentaires_versees", "pensions_alimentaires_percues",
    "deficit_foncier", "revenus_etrangers", "prelevements_sociaux",
    "reductions_credits_impot",
)


# ---------------------------------------------------------------------------
# La lecture déterministe.
# ---------------------------------------------------------------------------

_SITUATIONS = (
    ("celibataire", ("celibataire",)),
    ("marie", ("marie", "mariee")),
    ("pacse", ("pacse", "pacsee")),
    ("divorce", ("divorce", "divorcee")),
    ("veuf", ("veuf", "veuve")),
)
_CIVILITES = re.compile(r"^(m\.|mme|mlle|monsieur|madame|mr)\s+", re.IGNORECASE)


def _situation_familiale(texte_sa: str) -> str | None:
    """Situation de famille, SEULEMENT si le document n'en propose qu'une.

    Une déclaration préremplie imprime toutes les cases à cocher côte à
    côte (« Célibataire Marié(e) Pacsé(e) Divorcé(e) Veuf(ve) ») et la case
    cochée n'existe pas dans la couche texte. Retenir la première trouvée
    reviendrait à marier un célibataire dans un KYC qu'il signe : quand
    plusieurs situations apparaissent, on ne conclut pas.

    Trois libellés : la DGFiP écrit aussi « Situation : Mariés » tout court. La forme nue
    exige son DEUX-POINTS : « Votre situation a changé : vous êtes désormais marié » est de
    la prose, pas un libellé, et l'ancre sans ponctuation y conclurait. La garde d'unicité
    ci-dessus reste par-dessus.
    """
    idx = -1
    for ancre in ("situation de famille", "situation du foyer", "situation :"):
        idx = texte_sa.find(ancre)
        if idx != -1:
            break
    if idx == -1:
        return None
    fenetre = texte_sa[idx: idx + 120]
    trouvees = [code for code, formes in _SITUATIONS if any(f in fenetre for f in formes)]
    return trouvees[0] if len(trouvees) == 1 else None


_ANCRES_DECLARANT = {
    # « Déclarant » sans rang (avis d'une personne seule) et « Titulaire » ;
    # « Vous » est la forme des avis qui ne numérotent pas leurs déclarants.
    1: ("declarant", "titulaire", "vous"),
    2: ("votre conjoint",),
}


def _declarant(texte: str, rang: int) -> Declarant | None:
    """Le bloc d'un déclarant : la ligne qui l'OUVRE porte son identité, les
    lignes suivantes son numéro fiscal et sa date de naissance.

    L'ancre « déclarant N » doit ouvrir la ligne : « Traitements, salaires
    (déclarant 1) » contient « déclarant 1 » et n'est pas un bloc
    d'identité. Deux repêchages, tous deux
    verrouillés par la CIVILITÉ (« M. », « Mme »...) qui doit suivre :

    - les ancres SANS rang (« Déclarant », « Titulaire », « Vous »,
      « Votre conjoint »), formes des avis qui ne numérotent pas ;
    - « déclarant N » en MILIEU de ligne : l'avis d'un couple rend ses deux
      colonnes d'un seul tenant, et « Déclarant 2 : Mme Sophie Benali »
      vivait au milieu de la ligne du premier.

    Sans civilité, on ne conclut pas : « Vous 7 200 EUR » (plafond PER) et
    « (déclarant 1) 96 000 EUR » (ventilation) portent les mêmes ancres et
    ne nomment personne.
    """
    lignes = texte.splitlines()
    debut = None
    identite = None
    for i, ligne in enumerate(lignes):
        nue = sans_accents(_sans_markdown(ligne))
        if re.match(rf"^declarant\s*{rang}\b", nue):
            debut = i
            identite = _sans_markdown(ligne)[len(f"declarant {rang}"):]
            break
    if debut is None:
        for i, ligne in enumerate(lignes):
            nue = sans_accents(_sans_markdown(ligne))
            propre = _sans_markdown(ligne)
            candidat = None
            for ancre in _ANCRES_DECLARANT.get(rang, ()):
                if re.match(rf"^{ancre}\b(?!\s*\d)", nue):
                    candidat = propre[len(ancre):]
                    break
            if candidat is None:
                milieu = re.search(rf"declarant\s*{rang}\b", nue)
                if milieu:
                    candidat = propre[milieu.end():]
            if candidat is None:
                continue
            candidat = candidat.strip().lstrip(":").strip()
            if _CIVILITES.match(candidat):
                debut = i
                identite = candidat
                break
    if debut is None or identite is None:
        return None
    identite = identite.strip().lstrip(":").strip()
    # L'avis d'un COUPLE met ses deux déclarants côte à côte, et la couche
    # texte du PDF rend la ligne d'un seul tenant : « Déclarant 1 : M. Karim
    # Benali Déclarant 2 : Mme Sophie Benali ». Le premier déclarant sortirait
    # avec le second collé à son nom, et ce nom part sur un recueil signé.
    # La coupe se fait sur le libellé
    # suivant, seule marque certaine que la colonne d'à côté a commencé.
    suivant = re.search(r"declarant\s*\d", sans_accents(identite))
    if suivant:
        identite = identite[: suivant.start()].strip().rstrip(":,;-").strip()
    identite = _CIVILITES.sub("", identite).strip()
    nom = prenom = None
    if identite:
        morceaux = identite.split()
        # L'avis imprime le NOM en capitales puis le prénom : le premier mot
        # entièrement en capitales est le nom, le reste le prénom.
        if len(morceaux) > 1 and morceaux[0].isupper():
            nom, prenom = morceaux[0], " ".join(morceaux[1:])
        else:
            nom = identite
    bloc: list[str] = []
    for ligne in lignes[debut + 1: debut + 7]:
        if re.match(r"^declarant\s*\d", sans_accents(_sans_markdown(ligne))):
            break
        bloc.append(ligne)
    corps = "\n".join(bloc)
    return Declarant(
        nom=nom,
        prenom=prenom,
        numero_fiscal=_compact(
            _valeur_apres_libelle(corps, "numero fiscal", "n° fiscal", "spi")
        ),
        date_naissance=parser_date_fr(
            _valeur_apres_libelle(corps, "date de naissance", "ne(e) le", "ne le")
        ),
    )


def _total_des_benefices(texte: str) -> float | None:
    """BIC + BNC + BA, ADDITIONNÉS quand l'avis les imprime séparément.

    Le champ dit ce qu'il attend : « Total des revenus BIC, BNC et BA ». La règle, elle,
    s'arrêtait à la PREMIÈRE des trois rubriques trouvées : un avis portant 11 000 EUR de
    bénéfices industriels et 4 500 EUR de bénéfices non commerciaux rendait 11 000. Le
    conseiller lisait un revenu professionnel amputé d'un tiers, sans rien qui le signale.

    Une ligne déjà agrégée (« BIC, BNC, BA ») gagne seule : additionner par
    dessus compterait deux fois. Les trois catégories, quand elles sont
    imprimées séparément, s'additionnent - c'est une somme, pas une
    estimation.
    """
    agregee = _montant_de_rubrique(texte, "bic, bnc, ba", "revenus bic")
    if agregee is not None:
        return agregee
    parts = [
        _montant_de_rubrique(texte, ancre)
        for ancre in (
            "benefices industriels et commerciaux",
            "benefices non commerciaux",
            "benefices agricoles",
        )
    ]
    trouves = [part for part in parts if part is not None]
    return sum(trouves) if trouves else None


# Le libellé de la référence, suivi IMMÉDIATEMENT de son numéro (10 à 16
# chiffres, espaces de lecture compris). Le pied de page DGFiP enchaîne ses
# références sur une seule ligne (« Numéro fiscal : ... - Référence de
# l'avis : 2440 187 662 918 ») : le libellé n'ouvre pas la ligne, ce que
# `valeur_apres_libelle` exige à bon droit ailleurs. Ici c'est la FORME qui
# autorise le milieu de phrase : sans numéro collé au libellé, rien n'est lu.
# Dix à seize chiffres, BORNÉS des deux côtés (les avis portent 13 ou 15
# chiffres selon le millésime). C'est la frontière arrière qui empêche
# l'avaleur, pas le compte : un run ouvert prenait le millésime qui suit
# (« 918 2025 » rendait dix-sept chiffres tronqués),
# et des chiffres contigus n'offrent aucun découpage qui satisfasse la
# borne - la lecture échoue en entier, l'abstention plutôt qu'une valeur
# polluée.
_REFERENCE_MI_LIGNE = re.compile(
    r"(?:reference|numero|n[°o])\s+de\s+l'avis\s*:?\s*"
    r"(?<!\d)((?:\d[ \t]*){9,15}\d)(?![ \t]*\d)"
)


def _reference_avis(texte: str, texte_sa: str) -> str | None:
    """La référence de l'avis : au libellé qui ouvre sa ligne d'abord, en
    milieu de ligne ensuite - et la forme chiffrée (10 à 16 chiffres)
    exigée sur les DEUX chemins. Le reste de ligne d'un libellé ouvrant
    avale ce qui le suit (« ... 918 2025 » faisait dix-sept chiffres) :
    hors forme, la regex bornée reprend, et à défaut on s'abstient."""
    valeur = _compact(
        _valeur_apres_libelle(
            texte, "reference de l'avis", "numero de l'avis", "n° de l'avis"
        )
    )
    if valeur and re.fullmatch(r"\d{10,16}", valeur):
        return valeur
    trouve = _REFERENCE_MI_LIGNE.search(texte_sa)
    return _compact(trouve.group(1)) if trouve else None


def _adresse_sans_millesime(valeur: str | None) -> str | None:
    """L'adresse débarrassée de l'année qui appartient à son libellé.

    L'avis écrit « Adresse au 1er janvier 2025 » : l'ancre s'arrête à
    « janvier », et l'année restait en tête de l'adresse (« 2025 12 place
    Bellecour »), qui partait telle quelle sur la fiche. Une adresse ne
    commence jamais par un millésime ; un numéro de voie à quatre chiffres
    commençant par 19 ou 20 est théoriquement possible mais serait suivi
    d'un mot de voie, pas de la fin du libellé - on ne coupe que le
    millésime SUIVI d'un numéro de voie.

    LE DEUX-POINTS COMPTE. La DGFiP imprime aussi
    « Adresse au 1er janvier 2026 : 14 rue de la Paix », et le millésime
    n'était alors plus suivi DIRECTEMENT d'un chiffre : la coupe ne se
    faisait pas et « 2026 : 14 rue de la Paix » s'est proposé sur une fiche.
    Un champ faux est plus grave qu'un champ non lu - il suffit d'un clic
    « Accepter » pour qu'il parte sur les documents que le client signe. Le
    banc ne le voyait pas, son corpus n'imprimait cette mention qu'en
    tableau, sans ponctuation.
    """
    if not valeur:
        return valeur
    return re.sub(r"^(?:19|20)\d{2}\s*[:.\-]?\s*(?=\d)", "", valeur.strip())


# LE TABLEAU DGFiP DU PLAFOND (vu sur l'avis d'un couple). La rubrique est un tableau à une
# colonne par personne du foyer, souvent coupé entre deux pages :
#
#     Plafond total de 2022......................... 12890 6410
#     Cotisations prises en compte pour 2023........ 5120
#     Plafond calculé sur les revenus de 2023....... + 6604 + 6721
#     Plafond pour les cotisations versées en 2024.. = 14256 = 14048
#
# Seule la DERNIÈRE ligne est le plafond disponible ; les autres sont les
# termes de son calcul, et les versements de l'année n'en sont pas un.
_LIGNE_PLAFOND_DISPONIBLE = "plafond pour les cotisations versees en"

# Les lignes du même tableau (et de la même page) qui portent des montants
# voisins et ne sont JAMAIS le plafond disponible.
_LIGNES_QUI_NE_SONT_PAS_LE_PLAFOND = (
    "versements epargne retraite", "versement epargne retraite",
    "cotisations prises en compte", "plafond total de", "plafond non utilise",
    "plafond calcule", "total des charges deduites",
)

# L'année qui suit le libellé (« versées en 2024 »), dans la cellule du
# libellé ou dans la sienne (« versées en | 2024 | = 14256 | ... »).
_ANNEE_DU_LIBELLE = re.compile(r"^[\s|]*((?:19|20)\d{2})(?![\d,])")

# Le renvoi de page clôt la rubrique (« suite en page suivante », « la suite
# de cet avis »).
_RENVOI_DE_PAGE = re.compile(
    r"suite (?:en |a la )?page suivante|>>>|la suite de (?:cet|votre) avis"
)


# Les termes du plafond disponible, une ligne par
# année, avant la ligne de résultat. Sur l'avis 2026 (revenus 2025) :
#
#     Plafond non utilisé pour les revenus de 2022.... 2150 0
#     Plafond non utilisé pour les revenus de 2023.... + 2310 + 6410
#     Plafond non utilisé pour les revenus de 2024.... + 2490 + 0
#     Plafond calculé sur les revenus de 2025......... + 6180 + 6040
#     Plafond pour les cotisations versées en 2026.... = 13130 = 12450
#
# Le plafond né des revenus R entre dans la carte de la fiche à l'année R + 1
# (comme `proposerPlafondsDeLAvis` le posait pour le plafond de l'année) : le
# plus ancien des quatre, perdu au 31/12 s'il n'est pas utilisé, tombe dans la
# plus ancienne colonne, celle que lit le montant à risque.
_TERME_DU_PLAFOND = re.compile(
    r"plafond (?:non utilise pour les revenus de|calcule sur les revenus de)\s*((?:19|20)\d{2})(?!\d)"
)


_NOMBRE_DU_TERME = re.compile(r"\d{1,3}(?:[ .]\d{3})+(?![\d])|\d+")


def _montants_du_terme(reste: str) -> list[float | None] | None:
    """Les montants d'une ligne de terme, colonne par colonne : cellules d'un
    tableau OCR (« | + 2310 | + 6410 | »), sinon séparés par « + » ou « = »,
    sinon les nombres un à un (« 2 150 0 » : 2 150 puis 0). Une cellule vide
    au milieu est la colonne d'un déclarant sans montant. None quand une
    cellule ne se relit pas. La somme contrôle le tout (`plafonds_par_annee`)."""
    if "|" in reste or re.search(r"[+=]", reste):
        cellules = reste.split("|") if "|" in reste else re.split(r"[+=]", reste)
        while cellules and not re.search(r"\d", cellules[0]):
            cellules = cellules[1:]
        while cellules and not cellules[-1].strip(" .:+="):
            cellules = cellules[:-1]
    else:
        cellules = _NOMBRE_DU_TERME.findall(reste)
    montants: list[float | None] = []
    for cellule in cellules:
        nue = cellule.strip(" .:+=")
        if not nue:
            montants.append(None)
            continue
        valeur = parser_montant(nue) if re.fullmatch(r"\d+(?:[ .]\d{3})*(?:,\d+)?", nue) else None
        if valeur is None:
            return None
        montants.append(valeur)
    return montants


def plafonds_par_annee(
    texte_sa: str,
) -> tuple[dict[str, float] | None, dict[str, float] | None]:
    """Le plafond disponible de chaque déclarant, détaillé par année de
    la carte de la fiche ({"2023": 2150, ..., "2026": 6180}), ou None. Le
    détail ne sert que s'il refait EXACTEMENT le total de la ligne de résultat
    (`plafonds_de_la_ligne_de_resultat`) : une colonne décalée, un montant mal
    lu, et rien n'est rendu plutôt qu'un faux. Le texte est attendu sans
    accents, en lignes."""
    totaux = plafonds_de_la_ligne_de_resultat(texte_sa)
    if totaux is None:
        return None, None
    colonnes: list[dict[str, float]] = [{}, {}]
    for ligne in re.sub(r"[ \t]+", " ", texte_sa).splitlines():
        terme = _TERME_DU_PLAFOND.search(ligne)
        if not terme:
            continue
        montants = _montants_du_terme(ligne[terme.end():])
        if montants is None or len(montants) > 2:
            return None, None
        annee = str(int(terme.group(1)) + 1)
        for rang, montant in enumerate(montants):
            if montant is not None:
                colonnes[rang][annee] = colonnes[rang].get(annee, 0.0) + montant
    detail: list[dict[str, float] | None] = []
    for total, colonne in zip(totaux, colonnes):
        juste = total is not None and colonne and abs(sum(colonne.values()) - total) < 0.5
        detail.append(colonne if juste else None)
    return detail[0], detail[1]


def _montant_credible_seul(cellule: str) -> float | None:
    """`montant_seul`, sauf « 000 » : la fin d'un montant que sa colonne a
    coupé, jamais un zéro (aucun montant n'ouvre sur un zéro suivi d'un
    chiffre)."""
    if re.match(r"-?0\d", re.sub(r"\s", "", cellule.strip())):
        return None
    return _montant_seul(cellule)


def _montants_en_colonnes(reste: str) -> list[float | None]:
    """Les montants d'une ligne de tableau, colonne par colonne, ou [] si on
    doute. Les colonnes restent à leur place.

    Trois écritures : « = 14256 = 14048 » (couche texte de l'avis), cellules
    « | » (OCR en tableau), un montant seul sans séparateur. Sans « = » ni
    « | », deux montants à espace de milliers ne se distinguent pas d'un seul
    (« 14 256 14 048 ») : on ne devine pas. Une cellule vide de l'OCR est la
    colonne d'un déclarant sans montant : elle rend None à sa place, sinon le
    plafond du déclarant 2 glisserait dans la colonne 1.
    """
    if "|" in reste:
        cellules = reste.split("|")
        if not re.search(r"\d", cellules[0]):
            cellules = cellules[1:]
        if cellules and not cellules[-1].strip():
            cellules = cellules[:-1]
    elif "=" in reste:
        cellules = reste.split("=")[1:]
    else:
        nu = reste.strip(" .:")
        valeur = parser_montant(nu) if re.fullmatch(r"\d+(?:,\d+)?", nu) else None
        return [valeur] if valeur is not None else []
    montants: list[float | None] = []
    for cellule in cellules:
        nue = cellule.strip(" .:=+")
        if not nue:
            montants.append(None)
            continue
        valeur = _montant_credible_seul(nue)
        if valeur is None:
            return []  # une cellule illisible décale les colonnes : rien plutôt que faux
        montants.append(valeur)
    return montants if any(m is not None for m in montants) else []


def plafonds_de_la_ligne_de_resultat(
    texte_sa: str,
) -> tuple[float | None, float | None] | None:
    """La ligne « Plafond pour les cotisations versées en N » : (colonne 1,
    colonne 2), ou None quand elle est absente ou illisible.

    Un seul montant : le déclarant 1. Un montant égal à l'année du libellé
    est l'année lue comme montant : la ligne est douteuse, None. Le texte est
    attendu sans accents, en lignes.
    """
    lignes = re.sub(r"[ \t]+", " ", texte_sa).splitlines()
    for rang, ligne in enumerate(lignes):
        position = ligne.find(_LIGNE_PLAFOND_DISPONIBLE)
        if position == -1:
            continue
        reste = ligne[position + len(_LIGNE_PLAFOND_DISPONIBLE):]
        annee = _ANNEE_DU_LIBELLE.match(reste)
        if annee:
            reste = reste[annee.end():]
        if not re.search(r"\d", reste):
            # Montants rejetés à la ligne par une mise en colonnes.
            suivante = next((l for l in lignes[rang + 1:] if l.strip()), "")
            reste = suivante if suivante.lstrip().startswith(("=", "|")) else ""
        montants = _montants_en_colonnes(reste)
        if annee and float(annee.group(1)) in montants:
            return None
        if montants:
            return montants[0], (montants[1] if len(montants) > 1 else None)
    return None


def _motif_du_montant(valeur: float | None) -> re.Pattern | None:
    """Le montant entier tel qu'un avis l'imprime : « 6416 », « 6 416 », « 6.416 »."""
    if valeur is None or not float(valeur).is_integer():
        return None
    chiffres = str(int(abs(valeur)))
    groupes = []
    while chiffres:
        groupes.insert(0, chiffres[-3:])
        chiffres = chiffres[:-3]
    return re.compile(r"(?<![\d,])" + r"[ .]?".join(groupes) + r"(?![\d])")


def corriger_plafonds_du_modele(avis: ChampsAvis, texte: str | None) -> list[str]:
    """Le plafond d'épargne retraite que le MODÈLE a lu, confronté au texte.

    Deux corrections, toutes deux déterministes :
    - la ligne de résultat du tableau DGFiP est lisible : elle fait foi, ses
      valeurs remplacent celles du modèle ;
    - sinon, un montant que le texte ne porte QUE sur des lignes qui ne sont
      pas le plafond disponible (versements, cotisations prises en compte,
      plafond total, non utilisé, calculé) est retiré. Un montant introuvable
      dans le texte reste tel quel (rien ne prouve ici qu'il est faux).

    L'avis est corrigé en place ; rend les champs corrigés, pour le journal.
    """
    if not texte:
        return []
    t = re.sub(r"[ \t]+", " ", sans_accents(texte))
    champs = ("plafond_epargne_retraite", "plafond_epargne_retraite_declarant_2")
    corriges = []
    lus = plafonds_de_la_ligne_de_resultat(t)
    if lus is not None:
        for champ, valeur in zip(champs, lus):
            if getattr(avis, champ) != valeur:
                setattr(avis, champ, valeur)
                corriges.append(champ)
        return corriges
    lignes = t.splitlines()
    for champ in champs:
        motif = _motif_du_montant(getattr(avis, champ))
        if motif is None:
            continue
        porteuses = [ligne for ligne in lignes if motif.search(ligne)]
        if porteuses and all(
            any(libelle in ligne for libelle in _LIGNES_QUI_NE_SONT_PAS_LE_PLAFOND)
            for ligne in porteuses
        ):
            setattr(avis, champ, None)
            corriges.append(champ)
    return corriges


def _plafonds_epargne_retraite(texte_sa: str) -> tuple[float | None, float | None]:
    """Les plafonds PER, en fin d'avis, tels que la DGFiP les imprime :
    une rubrique, une phrase de millésime, puis une ligne par déclarant.

    La ligne de résultat du tableau DGFiP (`plafonds_de_la_ligne_de_resultat`)
    fait foi quand elle est là.

    Deux pièges, tous deux vus dans de vrais avis :
    - « Plafond pour les revenus 2024 » : le millésime précède le montant
      et devenait le plafond (2 024 €) ;
    - « - déclarant 1 : 6 240 » : le « 1 » du rang précède le montant.
    D'où le nettoyage des millésimes puis l'exigence d'un montant
    CRÉDIBLE (trois chiffres, un séparateur ou des décimales).

    Un renvoi de page (« Suite en page suivante >>> ») clôt la fenêtre :
    sur une couche texte non mise en page,
    ce qui le suit est l'en-tête d'un autre tableau et ses montants.
    """
    lus = plafonds_de_la_ligne_de_resultat(texte_sa)
    if lus is not None:
        return lus
    idx = -1
    for ancre in ("plafond epargne retraite", "plafond de deduction epargne retraite",
                  "plafond de deduction pour l'epargne retraite",
                  "plafond epargne retraite non utilise"):
        idx = texte_sa.find(ancre)
        if idx != -1:
            idx += len(ancre)
            break
    if idx == -1:
        return None, None
    fenetre = texte_sa[idx: idx + 400]
    renvoi = _RENVOI_DE_PAGE.search(fenetre)
    if renvoi:
        fenetre = fenetre[: renvoi.start()]
    bloc = _MILLESIME.sub(" ", _DATE_QUELCONQUE.sub(" ", fenetre))

    def _apres(ancre: str) -> float | None:
        position = bloc.find(ancre)
        if position == -1:
            return None
        trouve = _MONTANT_CREDIBLE.search(bloc[position + len(ancre):])
        return parser_montant(trouve.group(1)) if trouve else None

    # « conjoint » : certains modèles nomment le second déclarant ainsi.
    declarant_2 = _premier_montant(_apres("declarant 2"), _apres("conjoint"))
    declarant_1 = _apres("declarant 1")
    if declarant_1 is None:
        # Non détaillé : le premier montant crédible du bloc est le plafond
        # du foyer.
        trouve = _MONTANT_CREDIBLE.search(bloc)
        declarant_1 = parser_montant(trouve.group(1)) if trouve else None
    return declarant_1, declarant_2


# CE QUI DIT UNE DÉCLARATION, PAS UN AVIS. La 2042 imprime la ligne du revenu fiscal de
# référence « pas encore calculé » et se dit elle-même « ne vaut pas avis d'imposition ».
# Sans cette garde, la règle prenait le « 1 » de « 1AJ » ou un millésime pour le revenu
# fiscal de référence, et la déclaration sortait en avis.
#
# Deux resserrements sur un motif qui classerait sans rejeter :
# « calculé » borné (« réduction d'impôt non calculée » n'est pas la
# déclaration) et « impôt » qui ne suit pas « d' » (réduction, crédit d'impôt).
# L'avis de situation déclarative (`_SITUATION_DECLARATIVE`) porte un revenu
# fiscal de référence calculé : ici il reste lu.
_DECLARATION_NON_LIQUIDEE = re.compile(
    r"ne (?:vaut|constitue) pas (?:un )?avis d.imp(?:ot|osition)"
    r"|(?:revenu fiscal de reference|(?<!d')impot)[^\n]{0,40}(?:pas encore|non) calcule\b"
)
_SITUATION_DECLARATIVE = "situation declarative"


def est_declaration_non_liquidee(texte: str | None) -> bool:
    """La pièce se dit une déclaration dont l'impôt n'est pas calculé :
    elle n'est pas un avis, rien ne s'y lit comme tel."""
    texte_sa = sans_accents(texte or "")
    return bool(_DECLARATION_NON_LIQUIDEE.search(texte_sa)) and (
        _SITUATION_DECLARATIVE not in texte_sa
    )
_ZERO_EXPLICITE = re.compile(r"(?<![\w,.-])0(?![\w,.])")


def _rfr_apres_le_libelle(texte_sa: str) -> float | None:
    """Le revenu fiscal de référence en prose, derrière son libellé.

    Repli de la rubrique, et il prenait n'importe quel nombre de la fenêtre :
    le « 1 » de « 1AJ », le millésime de « en 2025 ». Désormais : dates et
    millésimes retirés, un montant CRÉDIBLE (trois chiffres, un séparateur ou
    des décimales), ou un « 0 » isolé, valeur explicite d'un foyer sans
    revenu imposable."""
    idx = texte_sa.find("revenu fiscal de reference")
    if idx == -1:
        return None
    debut = idx + len("revenu fiscal de reference")
    fenetre = _MILLESIME.sub(" ", _DATE_QUELCONQUE.sub(" ", texte_sa[debut: debut + 40]))
    trouve = _MONTANT_CREDIBLE.search(fenetre)
    if trouve:
        return parser_montant(trouve.group(1))
    return 0.0 if _ZERO_EXPLICITE.search(fenetre) else None


# « Impôt et prélèvements sociaux sur les revenus de 2022 », « Solde d'impôt sur
# les revenus 2022 » : l'année des revenus, telle que l'avis l'imprime (jamais
# « pour les revenus de », celle du plafond d'épargne retraite).
_ANNEE_DES_REVENUS = re.compile(
    r"\bsur les revenus (?:de |et prelevements sociaux (?:de )?)?((?:19|20)\d{2})\b"
)
# Repêchage quand l'avis n'imprime pas la forme
# « sur les revenus » : la première année après « revenus », sauf celle du
# plafond (« pour les revenus de 2025 »).
_ANNEE_APRES_REVENUS = re.compile(r"(?<!pour les )revenus\D{0,12}(\d{4})")


def annee_des_revenus_de_l_avis(texte: str | None) -> int | None:
    """L'année des revenus qu'un avis d'impôt imprime, si une seule s'y lit ;
    None sinon (aucune, ou deux années différentes).

    Sans elle, l'avis établi en 2023 sur les revenus de 2022 sortait
    « revenus 2023 ». Lu par la règle (`lire_avis_imposition`) et sur la sortie du
    modèle (`relecture_avis.ecarter_les_rubriques_confondues`)."""
    annees = {int(m.group(1)) for m in _ANNEE_DES_REVENUS.finditer(sans_accents(texte or ""))}
    return annees.pop() if len(annees) == 1 else None


def lire_avis_imposition(texte: str) -> ChampsAvis | None:
    """Les champs d'un avis d'imposition lus dans sa couche texte.

    None quand le REVENU FISCAL DE RÉFÉRENCE ne s'y trouve pas : il est la
    signature de l'avis (aucun autre document ne le porte). Sans lui, ou
    bien la pièce n'est pas un avis, ou bien le PDF est un scan sans
    couche texte : dans les deux cas la règle ne conclut pas et l'appelant
    passe la main à l'IA.

    None aussi sur une déclaration qui se dit non liquidée
    (`_DECLARATION_NON_LIQUIDEE`) : elle n'est pas un avis, la pièce suit le
    classement par son titre (`nature_document`).

    Plusieurs libellés par champ : les intitulés varient d'un
    millésime et d'un modèle d'avis à l'autre.
    """
    if not texte or not texte.strip():
        return None
    texte_sa = sans_accents(texte)
    if est_declaration_non_liquidee(texte):
        return None
    rfr = _premier_montant(
        _montant_de_rubrique(
            texte, "revenu fiscal de reference", "revenu fiscal de référence"
        ),
        _rfr_apres_le_libelle(texte_sa),
    )
    if rfr is None:
        return None

    # L'année DES REVENUS (`annee_des_revenus_de_l_avis`) : la
    # première année après « revenus » peut être celle du plafond
    # d'épargne retraite imprimé plus haut. Deux années des revenus
    # différentes se taisent ; le repêchage ne joue que si l'avis n'imprime
    # aucune « sur les revenus ».
    annee = annee_des_revenus_de_l_avis(texte)
    if annee is None and not _ANNEE_DES_REVENUS.search(texte_sa):
        trouve = _ANNEE_APRES_REVENUS.search(texte_sa)
        if trouve:
            annee = int(trouve.group(1))
    # « Personnes à charge : 2 enfants » : l'ancre
    # longue d'abord, la courte en repêchage - elle est contenue dans la
    # longue, le champ visé est le même. Borne de plausibilité : la
    # rubrique « Réduction pour personnes à charge : 1 500 EUR » porte la
    # même ancre et un MONTANT ; un foyer fiscal n'a jamais vingt
    # personnes à charge.
    a_charge = _premier_montant(
        _premier_nombre(texte_sa, "nombre de personnes a charge", fenetre=20),
        _premier_nombre(texte_sa, "personnes a charge", fenetre=20),
    )
    if a_charge is not None and not 0 <= a_charge <= 20:
        a_charge = None
    plafond_1, plafond_2 = _plafonds_epargne_retraite(texte_sa)
    detail_1, detail_2 = plafonds_par_annee(texte_sa)

    return ChampsAvis(
        annee_revenus=annee,
        reference_avis=_reference_avis(texte, texte_sa),
        date_etablissement=parser_date_fr(
            _valeur_apres_libelle(
                texte, "date d'etablissement", "etabli le",
                "date de mise en recouvrement",
            )
        ),
        situation_familiale=_situation_familiale(texte_sa),
        declarant_1=_declarant(texte, 1),
        declarant_2=_declarant(texte, 2),
        adresse=_adresse_sans_millesime(
            _valeur_apres_libelle(
                texte, "adresse au 1er janvier", "adresse du foyer", "adresse"
            )
        ),
        # « nombre de part » et pas « nombre de parts » : la DGFiP écrit
        # aussi « Nombre de part(s) », et l'ancre au pluriel ne s'y trouve
        # pas, et le foyer sortirait sans quotient familial. La forme courte couvre les
        # deux, le nombre suit dans les deux cas.
        nombre_parts=_premier_nombre(texte_sa, "nombre de part", fenetre=20),
        nombre_personnes_a_charge=int(a_charge) if a_charge is not None else None,
        revenu_fiscal_reference=rfr,
        revenu_brut_global=_montant_de_rubrique(texte, "revenu brut global"),
        revenu_imposable=_montant_de_rubrique(
            texte, "revenu net imposable", "revenu imposable"
        ),
        impot_net=_montant_de_rubrique(
            texte, "impot sur le revenu net", "montant de l'impot net",
            "impot net a payer", "montant de votre impot", "impot net",
        ),
        taux_marginal_imposition=_pourcentage(
            texte_sa, "taux marginal d'imposition", "taux marginal"
        ),
        taux_prelevement_source=_pourcentage(
            texte_sa, "taux de prelevement a la source",
            "votre taux de prelevement", "taux personnalise",
        ),
        plus_values=_montant_de_rubrique(texte, "plus-values", "plus values"),
        # Les intitulés de la ventilation varient (case fiscale, libellé
        # long, colonne) : on essaie les formes rencontrées.
        salaires_declarant_1=_montant_de_rubrique(
            texte, "traitements, salaires (declarant 1)",
            "traitements et salaires (declarant 1)",
            # Le même libellé SANS parenthèses :
            # l'ancre comparée telle quelle ne les efface pas.
            "traitements et salaires declarant 1", "salaires - declarant 1",
            "salaires declarant 1", "salaires nets - declarant 1", "case 1aj",
        ),
        salaires_declarant_2=_montant_de_rubrique(
            texte, "traitements, salaires (declarant 2)",
            "traitements et salaires (declarant 2)",
            "traitements et salaires declarant 2", "salaires - declarant 2",
            "salaires declarant 2", "salaires nets - declarant 2", "case 1bj",
        ),
        pensions_retraites=_montant_de_rubrique(
            texte, "pensions, retraites, rentes", "pensions, retraites et rentes",
            "pensions retraites rentes", "retraites et pensions",
            "pensions nettes imposables", "case 1as",
        ),
        revenus_fonciers_nets=_montant_de_rubrique(
            texte, "revenus fonciers nets", "revenus fonciers"
        ),
        revenus_capitaux_mobiliers=_montant_de_rubrique(
            texte, "revenus de capitaux mobiliers",
            "revenus des capitaux mobiliers",
            "revenus des valeurs et capitaux mobiliers",
        ),
        bic_bnc_ba=_total_des_benefices(texte),
        impot_ifi=_montant_de_rubrique(
            texte, "impot sur la fortune immobiliere", "montant de l'ifi", "ifi"
        ),
        plafond_epargne_retraite=plafond_1,
        plafond_epargne_retraite_declarant_2=plafond_2,
        plafond_epargne_retraite_par_annee=detail_1,
        plafond_epargne_retraite_par_annee_declarant_2=detail_2,
        pensions_alimentaires_versees=_montant_de_rubrique(
            texte, "pensions alimentaires versees"
        ),
        pensions_alimentaires_percues=_montant_de_rubrique(
            texte, "pensions alimentaires percues",
            "pensions alimentaires recues",
        ),
        deficit_foncier=_montant_de_rubrique(
            texte, "deficit foncier de l'annee", "deficit foncier"
        ),
        revenus_etrangers=_montant_de_rubrique(
            texte, "revenus de source etrangere", "revenus etrangers"
        ),
        # « Contributions sociales » est l'autre nom des prélèvements
        # sociaux sur les avis. Le sous-titre
        # « Impôt sur le revenu - Prélèvements sociaux - ... » reste hors
        # d'atteinte : `montant_de_rubrique` exige que l'ancre OUVRE la
        # ligne, et un titre n'ouvre pas sur sa rubrique.
        prelevements_sociaux=_montant_de_rubrique(
            texte, "prelevements sociaux", "contributions sociales"
        ),
        reductions_credits_impot=_montant_de_rubrique(
            texte, "total des reductions et credits d'impot",
            "total des reductions d'impot et credits d'impot",
            "reductions et credits d'impot",
        ),
    )


# ---------------------------------------------------------------------------
# Des champs lus aux propositions du bilan.
# ---------------------------------------------------------------------------

# Les cinq paliers du barème, seules valeurs que le Select « TMI » du front
# accepte (FicheClient.tsx). Un avis peut imprimer un taux moyen ou un taux
# hors palier : on l'arrondit au palier LE PLUS PROCHE plutôt que de
# proposer une valeur que le Select refuserait d'afficher.
_PALIERS_TMI = (0, 11, 30, 41, 45)

# Ce que l'acceptation d'une proposition ÉCRIT dans le bilan : des clés de
# `FicheData` en dot-path, aucune inventée. Tout le reste de l'avis se
# propose en INFORMATION : le front ne porte pas de champ pour les revenus
# fonciers, les capitaux mobiliers ou les BIC/BNC/BA, et on ne crée pas de
# champ dans FicheData pour les loger (règle du repo : le front fait cahier
# des charges).
CIBLES_AVIS = frozenset({
    "personne1.revenuAnnuel",
    "personne2.revenuAnnuel",
    "personne1.dateNaissance",
    "personne2.dateNaissance",
    "impotRevenu",
    "pensionsAlimentaires",
    "tmi",
    "revenuFiscalReference",
    # Le revenu imposable (base de
    # l'escalier indicatif) et les parts de l'avis, saisis par le CGP ; les
    # parts dans leur propre clé, `nbParts` étant la valeur retenue que
    # l'écran réécrit à chaque enregistrement.
    "revenuImposable",
    "nbPartsSaisi",
    "ifi",
    "ifiMontant",
    "adresse",
    "codePostal",
    "ville",
    "personnesACharge",
})

# Champ de l'avis -> champ visé de FicheData, pour ce qui se transpose tel
# quel. L'IFI, l'adresse et les déclarants demandent un traitement (case à
# cocher, découpe, imbrication) : ils sont traités à la main plus bas.
_CIBLES_DIRECTES = {
    "salaires_declarant_1": "personne1.revenuAnnuel",
    "salaires_declarant_2": "personne2.revenuAnnuel",
    "impot_net": "impotRevenu",
    "pensions_alimentaires_versees": "pensionsAlimentaires",
    "revenu_fiscal_reference": "revenuFiscalReference",
    "revenu_imposable": "revenuImposable",
    "nombre_parts": "nbPartsSaisi",
    "nombre_personnes_a_charge": "personnesACharge",
}

# Ce que l'avis porte et que le bilan n'a pas de champ pour recevoir : ces
# valeurs se proposent en information (le CGP les voit, rien ne s'écrit).
# `plafond_epargne_retraite` est de celles-là et la fiche lui donne une
# carte dédiée.
_INFORMATIONS = (
    "annee_revenus", "reference_avis", "date_etablissement",
    "situation_familiale", "revenu_brut_global",
    "taux_prelevement_source", "plus_values", "pensions_retraites",
    "revenus_fonciers_nets", "revenus_capitaux_mobiliers", "bic_bnc_ba",
    "plafond_epargne_retraite", "plafond_epargne_retraite_declarant_2",
    "pensions_alimentaires_percues", "deficit_foncier", "revenus_etrangers",
    "prelevements_sociaux", "reductions_credits_impot",
)
_ADRESSE_CP_VILLE = re.compile(r"^(.*?)[\s,]*\b(\d{5})\b[\s,]*(.+)$")


def tmi_au_palier(taux: float | None) -> str | None:
    """La TMI lue, ramenée au palier du barème le plus proche et écrite
    comme le Select du front l'attend (« 0% », « 11% », « 30% », « 41% »,
    « 45% »). Un taux hors palier n'est pas rejeté : il est arrondi, et
    c'est le CGP qui accepte ou non la proposition."""
    if taux is None:
        return None
    return f"{min(_PALIERS_TMI, key=lambda p: abs(p - taux))}%"


def _date_a_la_francaise(iso: str | None) -> str | None:
    """« 1979-03-14 » -> « 14/03/1979 », la forme que le bilan saisit."""
    if not iso:
        return None
    trouve = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso.strip())
    return f"{trouve.group(3)}/{trouve.group(2)}/{trouve.group(1)}" if trouve else iso


def _texte_montant(valeur: float | int | None) -> str | None:
    """Un montant tel que le bilan le saisit : entier quand il l'est (le
    front stocke des chaînes libres, « 62400 » et non « 62400.0 »)."""
    if valeur is None:
        return None
    return str(int(valeur)) if float(valeur).is_integer() else str(valeur)


# Blancs souples : l'OCR coupe ou double les espaces (« taux\nmarginal »).
_TMI_IMPRIMEE = re.compile(r"taux\s+marginal|\btmi\b")


def ecarter_la_tmi_non_imprimee(avis: ChampsAvis, texte: str | None) -> list[str]:
    """La TMI ne se propose que lue sur l'avis. Un taux
    que le MODÈLE rend alors que le texte ne porte ni « taux marginal » ni
    « TMI » n'a pas été lu : il a été déduit, et il tombe.

    L'avis est corrigé en place ; rend les champs corrigés, pour le journal."""
    if avis.taux_marginal_imposition is None or _TMI_IMPRIMEE.search(
        sans_accents(texte or "")
    ):
        return []
    avis.taux_marginal_imposition = None
    return ["taux_marginal_imposition"]


def propositions_avis(avis: ChampsAvis | None) -> dict[str, str]:
    """Les champs d'un avis prêts à devenir des propositions.

    Clé : le champ VISÉ. Un dot-path `FicheData` (dans `CIBLES_AVIS`)
    quand l'acceptation doit écrire le bilan, un nom métier sinon. Valeur :
    son texte, tel que le bilan le stocke.

    Rien de vide n'est proposé, rien n'est deviné : un champ que l'avis ne
    porte pas ne fait pas de ligne.
    """
    if avis is None:
        return {}
    champs: dict[str, str | None] = {}
    for source, cible in _CIBLES_DIRECTES.items():
        champs[cible] = _texte_montant(getattr(avis, source))
    # La TMI ne se propose que LUE sur l'avis. Déduite du quotient familial
    # quand l'avis ne l'imprime pas, elle se proposerait comme une valeur de
    # l'avis alors qu'elle serait calculée par l'outil. Non
    # imprimée, la TMI reste vide et le CGP la saisit.
    champs["tmi"] = tmi_au_palier(avis.taux_marginal_imposition)
    if avis.impot_ifi is not None:
        # L'IFI absent de l'avis ne coche PAS la case à faux : ce foyer peut
        # le devoir sans que cet avis-là le dise.
        champs["ifi"] = "true"
        champs["ifiMontant"] = _texte_montant(avis.impot_ifi)
    for rang, declarant in ((1, avis.declarant_1), (2, avis.declarant_2)):
        if declarant is None:
            continue
        # Le schéma range les dates en AAAA-MM-JJ ; le BILAN les saisit en
        # JJ/MM/AAAA (placeholder du champ, FicheClient.tsx). Le front fait
        # cahier des charges sur ce qu'il affiche : on propose sa forme.
        champs[f"personne{rang}.dateNaissance"] = _date_a_la_francaise(
            declarant.date_naissance
        )
        champs[f"declarant_{rang}_nom"] = declarant.nom
        champs[f"declarant_{rang}_prenom"] = declarant.prenom
        champs[f"declarant_{rang}_numero_fiscal"] = declarant.numero_fiscal
    if avis.adresse:
        # Le bilan range l'adresse en trois champs ; l'avis l'imprime d'un
        # bloc. Sans code postal reconnaissable, on ne découpe pas : tout
        # part dans `adresse` et le CGP complète.
        decoupe = _ADRESSE_CP_VILLE.match(avis.adresse.strip())
        if decoupe:
            champs["adresse"] = decoupe.group(1).strip()
            champs["codePostal"] = decoupe.group(2)
            champs["ville"] = decoupe.group(3).strip()
        else:
            champs["adresse"] = avis.adresse.strip()
    for nom in _INFORMATIONS:
        valeur = getattr(avis, nom)
        champs[nom] = (
            _texte_montant(valeur) if isinstance(valeur, (int, float)) else valeur
        )
    # Le détail par année, en information, un JSON {"2026": "6180", ...}
    # que la carte des plafonds de la fiche relit (`PlafondEpargneRetraiteCard`).
    for nom in (
        "plafond_epargne_retraite_par_annee",
        "plafond_epargne_retraite_par_annee_declarant_2",
    ):
        detail = getattr(avis, nom)
        if detail:
            champs[nom] = json.dumps(
                {annee: _texte_montant(montant) for annee, montant in sorted(detail.items())}
            )
    return {
        champ: valeur.strip()
        for champ, valeur in champs.items()
        if isinstance(valeur, str) and valeur.strip()
    }
