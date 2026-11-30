"""Lecture déterministe des relevés qui alimentent le patrimoine financier.

Assurance-vie / capitalisation / PER, SCPI, épargne
salariale, relevé de situation retraite.

Ces quatre-là ne remplissent pas un champ scalaire du bilan : ils
décrivent **une ligne de plus** de `placementsFinanciers`.
D'où une sortie différente des autres lecteurs : une ligne prête à
ajouter, plus le résumé que le conseiller lit avant de trancher.

Chaque lecteur porte sa GARDE de conclusion : sans le
montant pour lequel le relevé existe, on ne conclut pas et l'IA prend la
main. Une ligne de patrimoine sans encours n'apprend rien au conseiller.
"""

import re

from pydantic import BaseModel

from app.services.lecture_pieces.communs import (
    _MONTANT_CREDIBLE,
    parser_date_fr,
    parser_montant,
    sans_accents,
    sans_markdown,
    valeur_apres_ancre,
)

# Le tableau visé dans `FicheData`.
CHAMP_PLACEMENTS = "placementsFinanciers"

_LIBELLES_RELEVE = [
    "souscripteur", "adherent", "titulaire", "assure", "numero de contrat",
    "reference du contrat", "n° de contrat", "date d'effet",
    "date de souscription", "date d'adhesion", "mode de gestion",
    "valeur de rachat", "epargne constituee", "montant de l'epargne",
    "cumul des versements", "total des versements",
    "montant des versements", "frais de gestion annuels",
    "frais de gestion", "frais sur versement", "versement programme",
    "date du dernier versement", "clause beneficiaire", "taux de rendement",
    "repartition de votre epargne", "nombre de parts", "valeur de retrait",
    "valeur de realisation", "capital constitue", "avoirs",
]

# Type de contrat, en DEUX passes.
#
# Un ordre unique se tromperait dès qu'un contrat en nommait un autre,
# et c'est le cas courant : un relevé d'assurance-vie dont les unités de
# compte sont des SCPI ressortait « Pierre-papier », et un relevé d'épargne
# salariale qui liste un « Plan d'épargne retraite collectif » ressortait
# « PER » (banc de mesure, deux relevés sur quatre).
#
# D'où la séparation : un motif FORT nomme le contrat lui-même et tranche
# seul ; un motif FAIBLE n'est qu'un indice, et ne sert que si aucun fort ne
# répond. « scpi » est faible parce qu'il désigne aussi bien le support
# qu'un contrat, « valeur de rachat » parce que tous les contrats en ont un.
# Le libellé est celui que la fiche affiche dans son tableau.
_TYPES_FORTS = [
    ("Épargne salariale (PEE, PERCO)",
     ("epargne salariale", "plan d'epargne entreprise", "plan d'epargne groupe",
      "pereco", "interessement", "participation")),
    ("PER", ("plan d'epargne retraite individuel", "per individuel", "perin",
             "contrat per")),
    ("Contrat de capitalisation", ("contrat de capitalisation",)),
    ("Assurance-vie", ("assurance-vie", "assurance vie",
                       "contrat d'assurance sur la vie")),
    ("Pierre-papier (SCPI, OPCI)",
     ("societe civile de placement immobilier", "parts de scpi",
      "bulletin de situation - scpi", "porteur de parts")),
    # Le PEA et le compte-titres : deux types du référentiel que le front sait afficher («
    # PEA », « Compte-titres » sont dans son Select). Le PEA AVANT le compte-titres : un
    # relevé de PEA se dit aussi « relevé de portefeuille titres ».
    ("PEA", ("plan d'epargne en actions", "plan d epargne en actions")),
    ("Compte-titres",
     ("compte titres", "releve de portefeuille titres", "compte de titres")),
    ("Compte de dépôt / courant",
     ("compte de depot", "compte courant", "releve de compte courant")),
]
_TYPES_FAIBLES = [
    ("PER", ("plan d'epargne retraite", "epargne retraite")),
    ("Contrat de capitalisation", ("capitalisation",)),
    ("Pierre-papier (SCPI, OPCI)", ("scpi", "opci")),
    ("Épargne salariale (PEE, PERCO)", ("pee", "perco")),
    ("PEA", ("pea",)),
    ("Assurance-vie", ("releve annuel de situation", "valeur de rachat")),
]


class LignePlacement(BaseModel):
    """Une ligne de `placementsFinanciers`, aux clés du front.

    `attribution` reste vide : rien sur un relevé ne dit à qui le contrat
    appartient dans un couple, et le deviner fausserait la répartition.
    Le conseiller la pose, c'est un clic.
    """

    type: str
    etablissement: str = ""
    encours: str = ""
    dateOuverture: str = ""
    attribution: str = ""


def _montant_hors_dates(texte_sa: str, *ancres: str, fenetre: int = 90) -> float | None:
    """Montant qui suit une ancre, dates effacées en chemin.

    « Valeur de rachat au 31/12/2025 » suivi de « 182 400,00 EUR » : la
    recherche ordinaire ramenait 31, le quantième de la date.
    Ce qu'une parenthèse contient précise le libellé, jamais le montant.
    """
    for ancre in ancres:
        idx = texte_sa.find(sans_accents(ancre))
        if idx == -1:
            continue
        segment = texte_sa[idx + len(ancre): idx + len(ancre) + fenetre]
        segment = re.sub(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", " ", segment)
        segment = re.sub(r"\([^)]{0,40}\)", " ", segment)
        trouve = _MONTANT_CREDIBLE.search(segment)
        if trouve:
            valeur = parser_montant(trouve.group(1))
            if valeur is not None:
                return valeur
    return None


_FIN_DE_MONTANT = re.compile(r"\d(?:\s*(?:eur|€))?$")


def _valorisation_en_colonne(texte_sa: str) -> float | None:
    """La valorisation d'un bulletin de SCPI, rangée en DERNIÈRE colonne.

    « SCPI | Nombre de parts | Valeur de la part | Valorisation » puis une
    ligne par SCPI : aucune ancre ne la lirait, le libellé est en tête de
    colonne et non devant son montant. Le montant est celui qui FERME chaque ligne sous l'en-tête,
    jamais le nombre de parts ni la valeur de la part.

    Plusieurs SCPI : la ligne « Total », sinon rien. Une ligne parmi
    plusieurs n'est pas l'encours du relevé, et l'IA lit mieux qu'un
    montant partiel.
    """
    lignes = [ligne.strip() for ligne in texte_sa.splitlines()]
    for rang, ligne in enumerate(lignes):
        if not ligne.endswith("valorisation") or ligne == "valorisation":
            continue
        montants: list[tuple[str, float]] = []
        for suivante in lignes[rang + 1:]:
            trouves = _MONTANT_CREDIBLE.findall(suivante)
            if not trouves or not _FIN_DE_MONTANT.search(suivante):
                break
            valeur = parser_montant(trouves[-1])
            if valeur is None:
                break
            montants.append((suivante, valeur))
        total = [v for texte, v in montants if texte.startswith("total")]
        if total:
            return total[0]
        if len(montants) == 1:
            return montants[0][1]
        return None
    return None


def _mot_present(forme: str, texte_sa: str) -> bool:
    """La forme apparaît-elle sur des FRONTIÈRES DE MOT ?

    Une inclusion nue confond les familles courtes : « pea » est dans
    « peau », « pee » dans « epee », « scpi » nulle part mais « opci » dans
    « opcimmo ». Le type commande la colonne du tableau de patrimoine : une
    confusion s'y voit sur un écran.
    """
    return re.search(rf"(?<![a-z0-9]){re.escape(forme)}(?![a-z0-9])", texte_sa) is not None


def _type_contrat(texte_sa: str) -> str:
    for table in (_TYPES_FORTS, _TYPES_FAIBLES):
        for libelle, formes in table:
            if any(_mot_present(forme, texte_sa) for forme in formes):
                return libelle
    return "Placement financier"


# Les mots qui ouvrent le TITRE du document. L'en-tête d'un relevé les colle
# au nom de la maison (« Amundi ESR Relevé annuel d'épargne salariale ») :
# c'est là qu'il faut couper, pas là qu'il faut renoncer.
_MOTS_DE_TITRE = (
    "releve", "bulletin", "situation", "attestation", "avis", "annexe",
    "extrait", "certificat", "recapitulatif", "etat de",
)

# Ce qui ouvre une ligne de LIBELLÉ, jamais un nom de maison. Une ligne qui
# commence ainsi n'est pas l'en-tête ; la fiche recevait « Votre épargne
# salariale » et « Souscripteur Bernard LEFEVRE » comme établissement.
_DEBUTS_DE_LIBELLE = (
    "votre", "vos", "monsieur", "madame", "souscripteur", "adherent",
    "titulaire", "assure", "associe", "beneficiaire", "nom ", "numero",
    "date ", "mode ", "contrat ", "plan ", "page",
)


def _etablissement(texte: str) -> str:
    """L'assureur ou la société de gestion, lu sur l'en-tête du relevé.

    Deux règles, chacune payée par un défaut mesuré :

    - **le titre se coupe, il ne fait pas renoncer.** Sauter toute ligne
      contenant « relevé » ou « bulletin » sautait l'en-tête entier, où le
      nom de la maison est pourtant en tête (« Generali Vie Relevé annuel de
      situation ») ; la lecture tombait alors sur la ligne suivante et
      rendait « Souscripteur Bernard LEFEVRE » comme assureur ;
    - **une ligne de libellé n'est pas un en-tête.** « Votre épargne
      salariale » partait sur la fiche en guise de teneur de compte.
    """
    for ligne in texte.splitlines():
        nue = sans_markdown(ligne)
        if not nue:
            continue
        nue_sa = sans_accents(nue)
        if nue_sa.startswith(_DEBUTS_DE_LIBELLE):
            continue
        coupures = [nue_sa.find(mot) for mot in _MOTS_DE_TITRE]
        debuts = [index for index in coupures if index > 0]
        candidat = nue[: min(debuts)].strip(" -:·|") if debuts else nue
        if len(candidat) < 3:
            continue  # la ligne n'était QUE le titre du document
        return candidat
    return ""


def lire_releve_placement(texte: str) -> LignePlacement | None:
    """Une ligne de placement lue dans un relevé, ou None.

    **Garde de conclusion** : sans le montant pour lequel le relevé
    existe (valeur de rachat, épargne constituée, valeur de retrait...),
    on ne conclut pas. Une ligne de patrimoine sans encours n'apprend rien
    au conseiller, et l'IA lit mieux une mise en page inconnue.
    """
    if not texte or not texte.strip():
        return None
    t = sans_accents(texte)
    encours = _montant_hors_dates(
        t,
        "valeur de rachat",
        "epargne constituee",
        "montant de l'epargne",
        "valeur de retrait",
        "valeur de realisation",
        "capital constitue",
        "total de vos avoirs",
        # Portefeuille titres et PEA : le montant pour lequel
        # le relevé existe s'y nomme « valorisation ».
        "valorisation totale",
        "valorisation du portefeuille",
        "evaluation du portefeuille",
        "total du portefeuille",
        # Compte de dépôt : le solde de CLÔTURE, jamais le précédent.
        # « nouveau solde » d'abord, et « solde au » ne peut pas attraper
        # « solde precedent au » - la sous-chaîne n'y est pas.
        "nouveau solde",
        "solde crediteur",
        "solde au",
    )
    if encours is None:
        encours = _valorisation_en_colonne(t)
    if encours is None:
        return None

    ouverture = parser_date_fr(
        valeur_apres_ancre(
            texte,
            ["date d'effet", "date de souscription", "date d'adhesion"],
            libelles=_LIBELLES_RELEVE,
        )
    )
    return LignePlacement(
        type=_type_contrat(t),
        etablissement=_etablissement(texte),
        encours=str(int(round(encours))),
        dateOuverture=ouverture or "",
    )


def resume_placement(ligne: LignePlacement) -> str:
    """Ce que le conseiller lit avant de trancher. Le bandeau affiche la
    valeur telle quelle : pour une ligne, c'est cette phrase, pas un JSON.
    """
    morceaux = [ligne.type]
    if ligne.etablissement:
        morceaux.append(ligne.etablissement)
    if ligne.encours:
        morceaux.append(f"{ligne.encours} EUR")
    if ligne.dateOuverture:
        morceaux.append(f"ouvert le {ligne.dateOuverture}")
    return " · ".join(morceaux)
