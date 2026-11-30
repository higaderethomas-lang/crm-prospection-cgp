"""Lecture déterministe d'un bulletin de paie.

Les ancres, la table de libellés et le garde-fou de conclusion ont été
appris sur des bulletins réels de plusieurs éditeurs de paie ; le schéma
rendu ici est aussi celui de l'extraction IA.

Ce que le bilan retient : l'employeur, le poste et le REVENU ANNUEL. Le
revenu annuel se lit dans le CUMUL net imposable, jamais dans le net du
mois multiplié par douze (primes, treizième mois, mois partiels) : c'est
pour ça que le portail réclame le bulletin de décembre.
"""

import re

from pydantic import BaseModel

from app.services.lecture_pieces.communs import (
    _MONTANT_CREDIBLE,
    parser_montant,
    sans_accents,
    sans_markdown,
    valeur_apres_ancre,
)

_SIRET = re.compile(r"\b(\d{3}\s?\d{3}\s?\d{3}\s?\d{5})\b")
_PERIODE_ISO = re.compile(r"\b(20\d{2})[-/](\d{2})\b")


class ChampsBulletinSalaire(BaseModel):
    """Ce qu'on lit d'un bulletin de paie, et ce que l'IA remplit quand la
    règle ne conclut pas."""

    employeur: str | None = None
    emploi: str | None = None
    net_imposable_cumul_annuel: str | None = None
    net_a_payer_du_mois: str | None = None
    salaire_brut_du_mois: str | None = None
    periode: str | None = None
    siret_employeur: str | None = None


# Libellés imprimés sur un bulletin, pas seulement ceux qu'on cherche : un
# bulletin met ses intitulés en colonne (Emploi / Qualification /
# Coefficient / Matricule), l'OCR les rend l'un sous l'autre puis rend les
# valeurs dans le même ordre. Sans cette table, le poste du salarié
# s'appellerait « Qualification », le libellé d'à côté.
_LIBELLES_BULLETIN = [
    "emploi", "qualification", "coefficient", "matricule",
    "n. securite sociale", "numero de securite sociale", "date d'entree",
    "date d'anciennete", "anciennete", "anciennete depuis le", "statut",
    "employeur", "raison sociale", "raison sociale de l'employeur",
    "salarie", "nom et prenom du salarie", "poste", "fonction", "periode",
    "convention collective", "siret", "urssaf", "categorie",
    "classification", "echelon", "indice", "horaire mensuel",
    "temps de travail",
    # En-têtes et intitulés du tableau de paie : ce sont des libellés eux
    # aussi, et c'est en les ignorant qu'une date d'ancienneté a valu
    # « SALAIRE BRUT ».
    "libelle", "base", "taux", "montant", "part salariale",
    "part patronale", "salaire brut", "salaire de base",
    "prime d'anciennete", "net a payer", "net imposable", "net social",
    "total des retenues", "cotisations",
]


def _montant_euros(texte_sa: str, *ancres: str, fenetre: int = 90) -> float | None:
    """Montant qui suit l'une des ancres, essayées DANS L'ORDRE (du plus
    spécifique au plus général : les éditeurs de paie désignent la MÊME
    ligne par « Salaire brut », « Total brut » ou « Rémunération brute »).

    Plusieurs ancres plutôt qu'un `or` : un montant nul est falsy, et
    `0.0 or autre` faisait disparaître les zéros légitimes.
    """
    for ancre in ancres:
        idx = texte_sa.find(sans_accents(ancre))
        if idx == -1:
            continue
        segment = texte_sa[idx + len(ancre): idx + len(ancre) + fenetre]
        segment = re.sub(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", " ", segment)
        # « Cumul net imposable (année 2025) | 26 200,00 » rendait 2025.
        segment = re.sub(r"\([^)]{0,40}\)", " ", segment)
        # La colonne BASE précède la colonne MONTANT : « Salaire brut
        # 151,67 h 4 200,00 » rendait 152 en salaire brut mensuel
        # (banc de mesure). Une quantité
        # porte son unité, un montant non : c'est ce qui les distingue.
        segment = re.sub(r"-?[\d ,.]+\s*(?:h|heures?|%|jours?)\b", " ", segment)
        trouve = _MONTANT_CREDIBLE.search(segment)
        if trouve:
            valeur = parser_montant(trouve.group(1))
            if valeur is not None:
                return valeur
    return None


def _nom_salarie(brut: str | None) -> str | None:
    """« M. Julien MERCIER » : le token tout en majuscules est le nom.

    Sert de GARDE de conclusion, pas de valeur proposée : l'état civil du
    bilan vient de la pièce d'identité, qui fait foi. Un bulletin qui ne
    nomme personne n'a pas été lu.
    """
    if not brut:
        return None
    tokens = [
        x for x in re.split(r"[\s,]+", brut)
        if x and x.rstrip(".").lower() not in ("m", "mr", "mme", "mlle")
    ]
    if not tokens:
        return None
    majuscules = [x for x in tokens if x.isupper() and len(x) > 1]
    return " ".join(majuscules) if majuscules else tokens[-1]


# Les intitulés de colonne d'un en-tête de bulletin. Un bulletin met
# l'employeur à gauche et le salarié à droite, sous leurs titres : la couche
# texte d'un PDF rend la ligne d'un seul tenant, et « Capgemini » y devient
# « Capgemini Salarie ». Un nom d'employeur ne finit
# pas par un de ces mots.
_ENTETES_DE_COLONNE = ("salarie", "salariee", "employeur", "beneficiaire")


# Une raison sociale ne contient pas d'adresse postale. La couche texte d'un
# bulletin colle pourtant les deux sur la même ligne (« Capgemini Technology
# Services 42 rue de la Republique, 69002 Lyon »), et c'est l'employeur
# entier qui partait au bilan.
_DEBUT_ADRESSE = re.compile(
    r"\s+\d{1,4}(?:\s?(?:bis|ter))?\s+(?:rue|avenue|av\.?|boulevard|bd\.?|chemin"
    r"|impasse|allee|place|route|quai|cours|voie|square|zone|zi|za)\b|\s+\d{5}\b",
    re.IGNORECASE,
)


def _sans_adresse(nom: str) -> str:
    """Le nom coupé à l'endroit où une adresse commence."""
    trouve = _DEBUT_ADRESSE.search(sans_accents(nom))
    coupe = nom[: trouve.start()] if trouve else nom
    return coupe.rstrip(" ,;-")


def _sans_entete_de_colonne(ligne: str) -> str:
    """La ligne d'en-tête débarrassée de l'intitulé de colonne qui l'a
    rejointe. Rend une chaîne vide s'il ne reste rien : une ligne qui n'est
    QUE le titre d'une colonne ne nomme aucun employeur."""
    mots = ligne.split()
    while mots and sans_accents(mots[-1]).strip(":.") in _ENTETES_DE_COLONNE:
        mots.pop()
    return " ".join(mots)


def _employeur_en_tete(texte: str) -> str | None:
    """L'employeur est souvent en tête de bulletin, SANS libellé : c'est
    l'en-tête du papier. On ne le prend que si ce n'est pas l'intitulé du
    document."""
    lignes = [sans_markdown(l) for l in texte.splitlines() if sans_markdown(l)][:6]
    if not lignes:
        return None
    premiere = _sans_entete_de_colonne(lignes[0])
    if not premiere:
        return None
    nue = sans_accents(premiere)
    if any(x in nue for x in ("bulletin", "fiche de paie", "periode")):
        return None
    # Un en-tête porte souvent la marque puis la raison sociale complète
    # (« ACME » puis « ACME Technology Services ») : c'est la seconde qui
    # identifie l'employeur, et que le bilan doit porter.
    for suivante in lignes[1:]:
        if suivante != premiere and premiere in suivante and len(suivante) > len(premiere):
            return _sans_adresse(suivante)
    return _sans_adresse(premiere)


def _nom_de_maison(valeur: str | None) -> str | None:
    """La valeur, si elle peut être une raison sociale ; None sinon.

    Le mot « employeur » ne sert pas qu'à présenter l'employeur : il vit aussi au milieu
    d'une phrase (« Plan d'épargne entreprise (PEE) - versement de l'employeur 120,00 »), et
    l'ancre y ramassait « 120,00 » comme raison sociale, qui partait ensuite au bilan. Une
    raison sociale porte au moins une lettre : c'est le seul filtre nécessaire, et il ne
    rejette aucun vrai nom.
    """
    if valeur and any(c.isalpha() for c in valeur):
        return valeur
    return None


def _texte(valeur: float | None) -> str | None:
    return None if valeur is None else str(int(round(valeur)))


def lire_bulletin_salaire(texte: str) -> ChampsBulletinSalaire | None:
    """Les champs d'un bulletin de paie, ou None si la règle ne conclut pas.

    **Garde de conclusion** : sans employeur, sans salarié nommé et
    sans au moins un montant, la lecture serait structurellement partielle
    et l'IA fait mieux (elle restitue l'employeur même sans libellé). On
    passe alors la main plutôt que de proposer une moitié de bulletin.
    """
    if not texte or not texte.strip():
        return None
    t = sans_accents(texte)

    employeur = _nom_de_maison(
        valeur_apres_ancre(
            texte,
            ["raison sociale de l'employeur", "raison sociale", "employeur"],
            libelles=_LIBELLES_BULLETIN,
        )
    ) or _employeur_en_tete(texte)
    salarie = _nom_salarie(
        valeur_apres_ancre(
            texte,
            ["nom et prenom du salarie", "salarie", "matricule"],
            libelles=_LIBELLES_BULLETIN,
        )
    )
    cumul = _montant_euros(
        t, "cumul net imposable", "net imposable annuel", "cumul imposable"
    )
    net = _montant_euros(
        t,
        "net a payer apres impot", "net paye", "net verse", "net a payer",
        "net a payer avant impot",
    )
    brut = _montant_euros(
        t, "salaire brut", "total brut", "remuneration brute", "montant brut"
    )

    if not (employeur and salarie and (cumul or net or brut)):
        return None

    trouve_siret = _SIRET.search(texte)
    trouve_periode = _PERIODE_ISO.search(texte)
    return ChampsBulletinSalaire(
        employeur=employeur,
        emploi=valeur_apres_ancre(
            texte,
            ["emploi", "poste", "fonction", "qualification"],
            libelles=_LIBELLES_BULLETIN,
        ),
        net_imposable_cumul_annuel=_texte(cumul),
        net_a_payer_du_mois=_texte(net),
        salaire_brut_du_mois=_texte(brut),
        periode=(
            f"{trouve_periode.group(1)}-{trouve_periode.group(2)}"
            if trouve_periode
            else None
        ),
        siret_employeur=(
            re.sub(r"\s", "", trouve_siret.group(1)) if trouve_siret else None
        ),
    )
