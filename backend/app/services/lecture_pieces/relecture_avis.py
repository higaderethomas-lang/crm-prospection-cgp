"""Un avis lu que l'avis lui-même contredit : la rubrique confondue tombe.

Appliqué à l'avis FUSIONNÉ (règle puis modèle) dans
`mistral_ocr._analyser_avis_imposition` : le modèle comble les trous de la
règle, et c'est là qu'une rubrique se lit sur la ligne d'une autre (un impôt
égal au revenu fiscal de référence, des revenus étrangers recopiés des
capitaux mobiliers, deux personnes à charge dans 2,5 parts de couple).

Mieux vaut un champ vide qu'un chiffre faux : un champ retiré ne se propose
pas, le CGP le saisit. Rien n'est calculé, rien n'est inventé.

raccourci: les montants et libellés coupés par une colonne étroite ne sont pas recollés ;
les lignes sont lues telles quelles. Effet : une rubrique coupée n'ancre pas son montant, et
le champ confondu tombe quand même (sens prudent). Upgrade : porter le recollage si un avis
réel le montre.
"""

from __future__ import annotations

import re

from app.services.lecture_pieces.avis_imposition import annee_des_revenus_de_l_avis
from app.services.lecture_pieces.communs import parser_montant, sans_accents
from app.services.lecture_pieces.plausibilite_fiscale import (
    impot_confondu,
    parts_plausibles,
    personnes_a_charge_plausibles,
    rcm_plausibles,
)

# Les libellés imprimés de chaque rubrique relue, tels qu'ils ouvrent leur
# ligne : au moins ceux de `lire_avis_imposition`, sinon une valeur que la
# règle a lue sur sa ligne tomberait faute d'y être retrouvée.
_RUBRIQUES: dict[str, tuple[str, ...]] = {
    "revenu_imposable": ("revenu net imposable", "revenu imposable"),
    "impot_net": (
        "impot sur le revenu net", "montant de l'impot net", "impot net a payer",
        "montant de votre impot", "impot net",
    ),
    "pensions_retraites": (
        "pensions, retraites", "retraites et pensions", "pensions retraites rentes",
        "pensions nettes imposables", "case 1as",
    ),
}

# Un montant à la française : un à trois chiffres puis des groupes de trois, ou
# un nombre d'au moins trois chiffres. Une miette n'est pas une somme.
_MONTANT = re.compile(
    r"(?<![\d,.])(\d{1,3}(?:[    ]\d{3})+(?:,\d+)?|\d+,\d+|\d{3,})(?![\d])"
)
_DATE = re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b")
_PARENTHESE = re.compile(r"\([^)]{0,40}\)")


def _nue(ligne: str) -> str:
    return " ".join(re.sub(r"\*\*|__|#+|\|", " ", ligne).split())


def _montants_de_la_rubrique(lignes: list[str], ancres: tuple[str, ...]) -> list[float]:
    """Les montants que portent les lignes ouvertes par la rubrique : ce qui
    suit l'ancre sur sa ligne, à défaut la ligne du dessous. Les parenthèses
    (« (4BA) ») et les dates ne sont pas des montants."""
    lus: list[float] = []
    for i, ligne in enumerate(lignes):
        nue = _nue(ligne)
        ancre = next((a for a in ancres if sans_accents(nue).startswith(a)), None)
        if ancre is None:
            continue
        reste = _DATE.sub(" ", _PARENTHESE.sub(" ", nue[len(ancre):]))
        if not _MONTANT.search(reste) and i + 1 < len(lignes):
            reste = _DATE.sub(" ", _PARENTHESE.sub(" ", _nue(lignes[i + 1])))
        for trouve in _MONTANT.finditer(reste):
            valeur = parser_montant(trouve.group(1))
            if valeur is not None and valeur not in lus:
                lus.append(valeur)
    return lus


def _porte(lignes: list[str], ancres: tuple[str, ...], valeur: float) -> bool:
    return any(abs(v - float(valeur)) < 0.005 for v in _montants_de_la_rubrique(lignes, ancres))


RUBRIQUES_QUI_NE_SONT_PAS_L_IMPOT = (
    "salaires_declarant_1", "salaires_declarant_2", "reductions_credits_impot",
    "revenu_fiscal_reference", "revenu_imposable", "revenu_brut_global",
)

# UN REVENU IMPOSABLE LU SUR LA LIGNE D'UNE AUTRE RUBRIQUE : égal au centime à une rubrique
# de revenus du même avis, sous un brut global plus grand, et sans montant sur sa propre
# ligne, il sort.
RUBRIQUES_QUI_NE_SONT_PAS_LE_REVENU_IMPOSABLE = (
    "revenus_capitaux_mobiliers", "revenus_fonciers_nets", "prelevements_sociaux",
    "reductions_credits_impot", "impot_net",
)


def _revenu_imposable_confondu(avis, lignes: list[str]) -> bool:
    rni, rbg = avis.revenu_imposable, avis.revenu_brut_global
    if rni is None or float(rni) == 0 or rbg is None or float(rni) >= float(rbg):
        return False
    autres = {nom: getattr(avis, nom) for nom in RUBRIQUES_QUI_NE_SONT_PAS_LE_REVENU_IMPOSABLE}
    if impot_confondu(rni, autres) is None:
        return False
    return not _porte(lignes, _RUBRIQUES["revenu_imposable"], rni)


_PARTS = re.compile(r"nombre de parts?(?:\(s\))?\s*:?\s*(.*)$")
_NOMBRE = re.compile(r"(?<![\d,.])(\d{1,2}(?:[,.]\d{1,2})?)(?![\d,.])")


def _parts_du_texte(lignes: list[str]) -> float | None:
    """Les parts imprimées derrière leur libellé, si une seule valeur
    plausible s'y lit."""
    trouvees: list[float] = []
    for ligne in lignes:
        m = _PARTS.search(sans_accents(_nue(ligne)))
        if m is None:
            continue
        for brut in _NOMBRE.findall(m.group(1)):
            valeur = float(brut.replace(",", "."))
            if parts_plausibles(valeur) and valeur not in trouvees:
                trouvees.append(valeur)
    return trouvees[0] if len(trouvees) == 1 else None


# DES PENSIONS LUES SUR LA LIGNE NETTE DES SALAIRES :
# « Salaires, pensions, rentes nets » totalise les deux catégories ; une
# pension égale à un montant de cette ligne sort, sauf si sa ligne la porte.
_LIGNE_NETTE_DES_SALAIRES = ("salaires, pensions, rentes nets", "salaires, pensions et rentes nets")


def _pensions_confondues(avis, lignes: list[str]) -> bool:
    valeur = avis.pensions_retraites
    if valeur is None:
        return False
    nets = _montants_de_la_rubrique(lignes, _LIGNE_NETTE_DES_SALAIRES)
    return any(abs(valeur - n) < 0.005 for n in nets) and not _porte(
        lignes, _RUBRIQUES["pensions_retraites"], valeur
    )


# DES REVENUS ÉTRANGERS RECOPIÉS D'UNE AUTRE RUBRIQUE : égaux à une autre rubrique de
# revenus du même avis, sans montant sur leur propre ligne, ils sortent (sans texte aussi :
# rien ne les ancre). Le brut global et le revenu fiscal de référence n'en sont pas : un
# foyer aux seuls revenus étrangers les a bien égaux.
_ANCRES_DES_REVENUS_ETRANGERS = (
    "revenus de source etrangere", "revenus etrangers", "revenus de l'etranger",
)
_RUBRIQUES_QUI_NE_SONT_PAS_LES_REVENUS_ETRANGERS = (
    "salaires_declarant_1", "salaires_declarant_2", "pensions_retraites",
    "revenus_fonciers_nets", "revenus_capitaux_mobiliers", "bic_bnc_ba", "plus_values",
    "pensions_alimentaires_percues",
)


def _revenus_etrangers_confondus(avis, lignes: list[str]) -> bool:
    valeur = avis.revenus_etrangers
    autres = {nom: getattr(avis, nom) for nom in _RUBRIQUES_QUI_NE_SONT_PAS_LES_REVENUS_ETRANGERS}
    if impot_confondu(valeur, autres) is None:
        return False
    return not _porte(lignes, _ANCRES_DES_REVENUS_ETRANGERS, valeur)


def _un_declarant(declarant) -> bool:
    return declarant is not None and any(v for v in declarant.model_dump().values())


def _personnes_a_charge_hors_des_parts(avis) -> bool:
    """DES PERSONNES À CHARGE QUE LES PARTS RENDENT IMPOSSIBLES. Le couple : la situation
    lue (le veuf qui a une personne à charge en garde le quotient), sinon un second
    déclarant. On ne lit pas la case de résidence alternée : `alternes=None`, et des parts
    au quart ne se jugent pas."""
    n = avis.nombre_personnes_a_charge
    if n is None or avis.nombre_parts is None:
        return False
    situation = avis.situation_familiale
    couple = (situation in ("marie", "pacse") or (situation == "veuf" and n >= 1)
              or (situation is None and _un_declarant(avis.declarant_2)))
    return not personnes_a_charge_plausibles(n, avis.nombre_parts, couple=couple, alternes=None)


# DES PRÉLÈVEMENTS SOCIAUX QU'AUCUNE ASSIETTE NE PORTE : 17,2 % des revenus du patrimoine,
# marge large ; sans assiette connue, jamais au-dessus du revenu brut global.
TAUX_PRELEVEMENTS_SOCIAUX = 0.172
MARGE_PRELEVEMENTS_SOCIAUX = 1.5
_REVENUS_DU_PATRIMOINE = ("revenus_fonciers_nets", "revenus_capitaux_mobiliers", "plus_values")


def _prelevements_sociaux_plausibles(valeur: float, avis) -> bool:
    patrimoine = sum(
        v for v in (getattr(avis, champ) for champ in _REVENUS_DU_PATRIMOINE)
        if isinstance(v, (int, float)) and v > 0
    )
    if patrimoine > 0:
        return valeur <= patrimoine * TAUX_PRELEVEMENTS_SOCIAUX * MARGE_PRELEVEMENTS_SOCIAUX
    rbg = avis.revenu_brut_global
    if isinstance(rbg, (int, float)) and rbg > 0:
        return valeur <= rbg
    return True


def ecarter_les_rubriques_confondues(avis, texte: str | None) -> list[str]:
    """Les champs retirés ou relus (l'année des revenus comprise) ; l'avis
    (`ChampsAvis`) est corrigé en place. Sans texte, un impôt ou des revenus étrangers confondus sortent
    (rien ne les ancre)."""
    if avis is None:
        return []
    lignes = texte.splitlines() if texte else []
    corriges: list[str] = []
    autres = {nom: getattr(avis, nom) for nom in RUBRIQUES_QUI_NE_SONT_PAS_L_IMPOT}
    if impot_confondu(avis.impot_net, autres) and not _porte(
        lignes, _RUBRIQUES["impot_net"], avis.impot_net
    ):
        avis.impot_net = None
        corriges.append("impot_net")
    if _revenu_imposable_confondu(avis, lignes):
        avis.revenu_imposable = None
        corriges.append("revenu_imposable")
    if avis.nombre_parts is not None and not parts_plausibles(avis.nombre_parts):
        avis.nombre_parts = None
    if avis.nombre_parts is None and lignes:
        parts = _parts_du_texte(lignes)
        if parts is not None:
            avis.nombre_parts = parts
            corriges.append("nombre_parts")
    if _personnes_a_charge_hors_des_parts(avis):
        avis.nombre_personnes_a_charge = None
        corriges.append("nombre_personnes_a_charge")
    if _pensions_confondues(avis, lignes):
        avis.pensions_retraites = None
        corriges.append("pensions_retraites")
    if _revenus_etrangers_confondus(avis, lignes):
        avis.revenus_etrangers = None
        corriges.append("revenus_etrangers")
    # LES CAPITAUX MOBILIERS DANS LE REVENU FISCAL DE RÉFÉRENCE
    # (`rcm_plausibles`) : le revenu
    # fiscal de référence les porte toujours, bruts ; au-delà de la marge, ils
    # sont lus sur une autre ligne.
    if avis.revenus_capitaux_mobiliers is not None and not rcm_plausibles(
        avis.revenus_capitaux_mobiliers, avis.revenu_fiscal_reference
    ):
        avis.revenus_capitaux_mobiliers = None
        corriges.append("revenus_capitaux_mobiliers")
    # Après les capitaux mobiliers : des capitaux retirés n'élargissent pas
    # l'assiette des prélèvements sociaux.
    if avis.prelevements_sociaux is not None and not _prelevements_sociaux_plausibles(
        avis.prelevements_sociaux, avis
    ):
        avis.prelevements_sociaux = None
        corriges.append("prelevements_sociaux")
    # L'ANNÉE D'UN AVIS EST CELLE DE SES REVENUS : l'avis l'imprime en toutes
    # lettres ; une seule année lue la pose, deux se taisent et laissent celle
    # de la fusion.
    annee = annee_des_revenus_de_l_avis(texte)
    if annee is not None and avis.annee_revenus != annee:
        avis.annee_revenus = annee
        corriges.append("annee_revenus")
    return corriges
