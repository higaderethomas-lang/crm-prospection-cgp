"""La forme juridique d'une société, ramenée au SIGLE que la fiche attend.

**Pourquoi un sigle et pas la forme écrite.** Le champ « Forme juridique »
de la fiche est un menu de sigles (`FORMES_JURIDIQUES_SOCIETE` dans
`frontend/src/components/societe/donnees.ts`), plus
« Sociétés civiles » et « Autre » avec un champ libre. Un document, lui, écrit la forme
en toutes lettres : « Société civile immobilière au capital de 1 000
euros », « Société d'exercice libéral à responsabilité limitée ». Proposer
la phrase remplirait la case d'une valeur que la liste ne connaît pas, à
côté de trente sociétés saisies en sigle : le tableau de synthèse du
patrimoine professionnel mettrait alors deux écritures de la même forme
sur deux lignes.

Le front fait cahier des charges, ici comme ailleurs : la table ci-dessous
ne contient QUE des sigles de sa liste, et rien d'autre ne se propose.

**L'ordre compte, du plus spécifique au plus général.** « Société par
actions simplifiée unipersonnelle » contient « société par actions
simplifiée » ; « société civile immobilière » contient « société civile ».
Le premier motif qui répond gagne, donc le plus long passe devant.

**Un sigle déjà écrit gagne sur la phrase**, et c'est le cas courant d'une
liasse fiscale (« Forme juridique SELARL (impôt sur les sociétés) ») : on
cherche d'abord le sigle sur des frontières de mot, la phrase ensuite.
"""

from __future__ import annotations

import re

from app.services.lecture_pieces.communs import sans_accents

# (sigle de la liste du front, formes écrites qui le désignent). L'ordre est
# celui de la recherche : du plus spécifique au plus général.
_FORMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("SASU", ("societe par actions simplifiee unipersonnelle",)),
    ("SAS", ("societe par actions simplifiee",)),
    (
        "EURL",
        ("entreprise unipersonnelle a responsabilite limitee",
         "societe a responsabilite limitee unipersonnelle"),
    ),
    ("SARL", ("societe a responsabilite limitee",)),
    ("SELARL",
     ("societe d'exercice liberal a responsabilite limitee",
      "societe d'exercice liberal a responsabilite limitee unipersonnelle")),
    ("SELASU", ("societe d'exercice liberal par actions simplifiee unipersonnelle",)),
    ("SELAS", ("societe d'exercice liberal par actions simplifiee",)),
    ("SELAFA", ("societe d'exercice liberal a forme anonyme",)),
    ("SELCA", ("societe d'exercice liberal en commandite par actions",)),
    ("SCCV", ("societe civile de construction vente",
              "societe civile immobiliere de construction vente")),
    ("SCI", ("societe civile immobiliere",)),
    ("SCP", ("societe civile professionnelle",)),
    ("SCM", ("societe civile de moyens",)),
    ("SCEA", ("societe civile d'exploitation agricole",)),
    ("SC", ("societe civile",)),
    ("SNC", ("societe en nom collectif",)),
    ("SCA", ("societe en commandite par actions",)),
    ("SCS", ("societe en commandite simple",)),
    ("SA", ("societe anonyme",)),
    ("EARL", ("exploitation agricole a responsabilite limitee",)),
    ("GAEC", ("groupement agricole d'exploitation en commun",)),
    ("GFA", ("groupement foncier agricole",)),
    ("GIE", ("groupement d'interet economique",)),
    ("EIRL", ("entreprise individuelle a responsabilite limitee",)),
    ("EI", ("entreprise individuelle",)),
    ("Micro-entreprise", ("micro entreprise", "microentreprise")),
    ("Association loi 1901", ("association loi 1901", "association declaree")),
    ("Fondation", ("fondation reconnue d'utilite publique", "fondation")),
    ("SCOP", ("societe cooperative et participative",
              "societe cooperative ouvriere de production")),
    ("SEM", ("societe d'economie mixte",)),
)

# Les sigles eux-mêmes, cherchés d'abord. Ceux de deux lettres en sont
# écartés : « SA » et « EI » vivent dans trop de mots pour se chercher nus,
# et leur forme écrite les rattrape.
_SIGLES = tuple(
    sigle for sigle, _ in _FORMES if len(sigle) > 2 and sigle.isupper()
)


#: Le menu du front n'a qu'une entrée pour les
#: sociétés civiles. Les sigles précis servent à RECONNAÎTRE la forme (l'ordre
#: du plus spécifique au plus général tient toujours), le menu reçoit son mot.
#: Mêmes formes que les catégories INSEE 65xx (`registre_entreprises`).
_SOCIETES_CIVILES = frozenset({"SCCV", "SCI", "SCP", "SCM", "SCEA", "SC", "EARL", "GAEC", "GFA"})


def sigle_de_forme(brut: str | None) -> str | None:
    """Le sigle de la forme juridique décrite, ou None. Une société civile
    se dit « Sociétés civiles », le mot du menu ; une forme précise hors menu
    (SELARL...) garde son sigle, que l'écran lit « Autre » et son texte.

    None n'est pas un échec : une forme qu'on ne sait pas ramener à la
    liste du front ne se propose pas. Remplir la case d'une écriture
    inconnue coûte plus cher que de la laisser vide, parce qu'elle se
    retrouve dans le tableau de synthèse du groupe.
    """
    if not brut:
        return None
    nu = sans_accents(brut)
    for sigle in _SIGLES:
        if re.search(rf"(?<![a-z0-9]){sigle.lower()}(?![a-z0-9])", nu):
            return _au_menu(sigle)
    for sigle, formes in _FORMES:
        if any(forme in nu for forme in formes):
            return _au_menu(sigle)
    return None


def _au_menu(sigle: str) -> str:
    return "Sociétés civiles" if sigle in _SOCIETES_CIVILES else sigle
