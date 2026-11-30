"""Lecture déterministe d'un livret de famille ou d'un acte de mariage.

Ce que cette pièce établit, et que RIEN d'autre du dossier ne porte : le
**régime matrimonial**. L'avis d'imposition donne la situation (« marié »),
jamais le régime ; or c'est le régime qui commande la propriété des biens,
donc le bilan patrimonial, donc ce qui est écrit sur les documents signés.
Sans ce lecteur, il se saisit à la main, sur une pièce que le portail
réclame déjà (quatre champs imprimés, mesurés par
`tools/mesurer_lecture_pieces`).

Trois pièces, une seule lecture : le livret de famille, l'extrait d'acte de
mariage et le contrat de mariage notarié écrivent tous le régime derrière
un libellé. La mise en page est celle du moteur d'ancres partagé
(`communs.valeur_apres_ancre`), qui sait déjà lire « libellé valeur » sur
une ligne comme sur la suivante.

**Ce que ce module refuse de conclure, et c'est le point délicat.** Un acte
de mariage porte le divorce en MENTION MARGINALE, ajoutée des années après,
en petits caractères sur le bord : c'est ce qu'un scan rate en premier.
Rendre « marié » sur l'absence de mention reviendrait à AFFIRMER l'état du
couple sur la foi de ce qu'on n'a pas lu, et cette affirmation remonterait
au régime matrimonial du dossier, donc aux documents signés. D'où la règle :
une mention de dissolution TROUVÉE éteint la proposition
de situation ; son absence ne la garantit pas, elle la laisse au CGP.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.services.lecture_pieces.communs import (
    parser_date_fr,
    sans_accents,
    valeur_apres_ancre,
)

# Le régime tel que le Select de la fiche l'écrit (`RegimeMatrimonial` dans
# `FicheClient.tsx`). Une valeur hors de cette liste s'afficherait VIDE sur
# la fiche : on ne propose que ce que l'écran sait recevoir. Les formes
# reconnues sont celles qu'impriment les actes, mentions entre parenthèses
# comprises (« Communauté réduite aux acquêts (à défaut de contrat) »).
_REGIMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    # Les formes les plus longues d'abord : « communauté universelle avec
    # attribution intégrale » contient « communauté universelle », et une
    # séparation avec société d'acquêts contient « séparation de biens ».
    (
        "Communauté universelle avec attribution intégrale au survivant",
        ("communaute universelle avec attribution integrale",
         "communaute universelle avec clause d'attribution integrale"),
    ),
    (
        "Communauté universelle",
        ("communaute universelle",),
    ),
    (
        "Communauté de meubles et acquêts",
        ("communaute de meubles et acquets",),
    ),
    (
        "Communauté réduite aux acquêts",
        ("communaute reduite aux acquets", "communaute legale",
         "communaute d'acquets", "reduite aux acquets"),
    ),
    (
        "Séparation de biens avec société d'acquêts",
        ("societe d'acquets",),
    ),
    (
        "Séparation de biens",
        ("separation de biens", "separation des biens", "separatiste"),
    ),
    (
        "Participation aux acquêts franco-allemande",
        ("franco-allemand", "franco allemand"),
    ),
    (
        "Participation aux acquêts",
        ("participation aux acquets",),
    ),
    (
        "PACS - indivision",
        ("regime de l'indivision", "indivision des biens"),
    ),
    (
        "PACS - séparation des patrimoines",
        ("separation des patrimoines",),
    ),
)

# La nature de l'acte, du plus spécifique au plus général. Un contrat de
# mariage notarié dit aussi « mariage » : il passe donc avant.
_TYPES_ACTE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("contrat_mariage", ("contrat de mariage", "regime matrimonial adopte par contrat")),
    ("livret_famille", ("livret de famille",)),
    ("acte_mariage", ("acte de mariage", "extrait d'acte de mariage",
                      "unis par le mariage", "celebration du mariage")),
    ("acte_naissance", ("acte de naissance", "extrait d'acte de naissance")),
)

# Ce qu'une mention marginale écrit quand l'union a pris fin. Trouvée, elle
# ÉTEINT la proposition de situation matrimoniale ; absente, elle ne prouve
# rien (cf. la tête de module).
_MENTIONS_DISSOLUTION: tuple[str, ...] = (
    "union dissoute", "mariage dissous", "divorce prononce",
    "jugement de divorce", "par divorce", "dissolution du mariage",
    "separation de corps",
)

# Les libellés IMPRIMÉS sur un acte, pas seulement ceux qu'on cherche : le
# moteur d'ancres s'en sert pour ne jamais rendre le libellé d'à côté en
# guise de valeur.
_LIBELLES_ACTE = [
    "epoux", "epouse", "conjoint", "conjointe", "futurs epoux",
    "date du mariage", "lieu du mariage", "date de naissance",
    "lieu de naissance", "regime matrimonial", "regime matrimonial adopte",
    "enfant", "enfants", "mentions marginales", "ne le", "nee le",
    "officier d'etat civil", "mairie", "commune", "acte n",
    "date de l'acte", "notaire", "etude",
]


class ChampsLivretFamille(BaseModel):
    """Schéma d'annotation d'un acte d'état civil, et INVITE de l'extraction.

    Les `description` SONT le prompt du modèle :
    elles se lisent comme une consigne, pas comme une note de code. Le
    régime y est contraint aux valeurs du Select de la fiche
    (`lib/regimes-matrimoniaux.ts`) - une autre s'afficherait vide à l'écran.
    """

    regime_matrimonial: str | None = Field(
        None,
        description=(
            "Régime matrimonial, EXACTEMENT l'une de ces valeurs : "
            "« Communauté réduite aux acquêts », « Séparation de biens », "
            "« Séparation de biens avec société d'acquêts », « Participation "
            "aux acquêts », « Participation aux acquêts franco-allemande », "
            "« Communauté universelle », « Communauté universelle avec "
            "attribution intégrale au survivant », « Communauté de meubles et "
            "acquêts », « Régime étranger », « PACS - séparation des "
            "patrimoines », « PACS - indivision ». Aucune autre formulation, "
            "et rien si l'acte ne le dit pas."
        ),
    )
    date_mariage: str | None = Field(
        None, description="Date du mariage au format AAAA-MM-JJ, si elle figure"
    )
    lieu_mariage: str | None = Field(
        None, description="Commune de célébration du mariage, si elle figure"
    )


@dataclass(frozen=True)
class ActeFamille:
    """Ce qu'une lecture aboutie d'un acte d'état civil porte."""

    type_acte: str
    regime_matrimonial: str | None
    date_mariage: str | None
    lieu_mariage: str | None
    union_dissoute: bool | None


def _type_acte(texte_sa: str) -> str | None:
    for code, formes in _TYPES_ACTE:
        if any(forme in texte_sa for forme in formes):
            return code
    return None


def _regime(brut: str | None) -> str | None:
    """Le régime ramené au mot du Select, ou None.

    Aucun repli : un régime que l'écran ne connaît pas ne se propose pas.
    Proposer un libellé libre remplirait la case d'une valeur que le Select
    afficherait vide, et le conseiller croirait avoir saisi.
    """
    if not brut:
        return None
    nu = sans_accents(brut)
    for libelle, formes in _REGIMES:
        if any(forme in nu for forme in formes):
            return libelle
    return None


def _dissoute(texte_sa: str) -> bool | None:
    """True si une mention dissout l'union, None sinon. JAMAIS False."""
    return True if any(m in texte_sa for m in _MENTIONS_DISSOLUTION) else None


def lire_livret_famille(texte: str) -> ActeFamille | None:
    """L'acte lu, ou None quand on ne conclut pas.

    **Garde de conclusion** : sans nature d'acte reconnue, et sans régime NI
    date de mariage, la lecture n'apprendrait rien à la fiche - l'IA lit
    mieux une mise en page inhabituelle. Un livret dont on ne lit que
    l'en-tête ne vaut pas une proposition.
    """
    if not texte or not texte.strip():
        return None
    texte_sa = sans_accents(texte)
    type_acte = _type_acte(texte_sa)
    if type_acte is None:
        return None

    regime = _regime(
        valeur_apres_ancre(
            texte,
            ["regime matrimonial adopte", "regime matrimonial", "regime"],
            libelles=_LIBELLES_ACTE,
        )
    )
    date_mariage = parser_date_fr(
        valeur_apres_ancre(
            texte,
            ["date du mariage", "date de celebration", "marie le", "mariage le"],
            libelles=_LIBELLES_ACTE,
        )
    )
    if regime is None and date_mariage is None:
        return None

    return ActeFamille(
        type_acte=type_acte,
        regime_matrimonial=regime,
        date_mariage=date_mariage,
        lieu_mariage=valeur_apres_ancre(
            texte,
            ["lieu du mariage", "mariage celebre a", "commune du mariage"],
            libelles=_LIBELLES_ACTE,
        ),
        union_dissoute=_dissoute(texte_sa),
    )


def propositions_livret_famille(lu: ActeFamille | None) -> dict[str, str]:
    """Ce qu'un acte propose au CGP, aux clés de `FicheData`.

    `regimeMatrimonial` et `situationMatrimoniale` sont des champs CIBLES du
    bilan ; la date et le lieu du mariage sont de l'INFORMATION (le front
    n'a pas de case pour eux, et le front fait cahier des charges : on n'en
    crée pas).

    La situation n'est proposée que sur un acte qui MARIE et dont aucune
    mention ne dit le contraire. Sur un acte de naissance, ou dès qu'une
    dissolution est lue, elle ne se propose pas : c'est au CGP de trancher
    l'état d'un couple, jamais à la lecture d'une pièce incomplète.
    """
    if lu is None:
        return {}
    champs: dict[str, str] = {}
    if lu.regime_matrimonial:
        champs["regimeMatrimonial"] = lu.regime_matrimonial
    marie = lu.type_acte in ("acte_mariage", "contrat_mariage", "livret_famille")
    if marie and lu.union_dissoute is None and lu.regime_matrimonial:
        champs["situationMatrimoniale"] = "Marié(e)"
    if lu.date_mariage:
        champs["date_mariage"] = lu.date_mariage
    if lu.lieu_mariage:
        champs["lieu_mariage"] = lu.lieu_mariage
    if lu.union_dissoute:
        # Une information qui ne s'écrit nulle part, et qui doit se VOIR :
        # c'est elle qui dit au conseiller de ne pas se fier au régime lu.
        champs["mention_dissolution"] = "union dissoute (mention marginale)"
    return champs
