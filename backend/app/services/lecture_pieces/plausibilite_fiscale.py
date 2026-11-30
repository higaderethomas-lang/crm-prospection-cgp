"""Plausibilité des rubriques d'un avis d'imposition : règles fiscales pures.

Personnes à charge contre les parts, capitaux mobiliers dans le revenu fiscal
de référence. `relecture_avis` l'applique à l'avis
lu après la fusion règle + modèle.
"""

from __future__ import annotations


def parts_plausibles(parts) -> bool:
    """Un multiple du quart, d'une à quinze parts (art. 194 et 195 du CGI ; quinze est une
    borne de plausibilité)."""
    try:
        valeur = float(parts)
    except (TypeError, ValueError):
        return False
    return 1 <= valeur <= 15 and abs(valeur * 4 - round(valeur * 4)) < 1e-6


def parts_minimales(personnes_a_charge: int, *, couple: bool, alternes: int = 0, sans_part: int = 0) -> float:
    """Les parts qu'un foyer a AU MOINS avec ce nombre de personnes à charge (art. 194 et 196 B du CGI) : une
    part par déclarant, une demi-part pour chacune des deux premières personnes à charge et une part à partir de
    la troisième, moitié moins en résidence alternée (rangées après les autres). Le parent isolé, l'invalidité,
    l'ancien combattant n'ajoutent que des parts : ils n'entrent pas dans le minimum. `sans_part` : les enfants
    mariés rattachés, qui ouvrent un abattement et pas de part."""
    a_part = max(personnes_a_charge - max(sans_part, 0), 0)
    alternes = min(max(alternes, 0), a_part)
    parts = 2.0 if couple else 1.0
    for rang in range(a_part):
        demi = 0.5 if rang < 2 else 1.0
        parts += demi / 2 if rang >= a_part - alternes else demi
    return parts


def personnes_a_charge_plausibles(
    personnes_a_charge, parts, *, couple: bool, alternes: int | None = 0, sans_part: int = 0,
) -> bool:
    """Le nombre de personnes à charge tient-il dans les parts lues (cas vu : un couple à
    2,50 parts lu avec deux personnes à charge) ? Sans parts plausibles, rien ne se juge
    (True). Une case de résidence alternée non lue (None) vaut zéro, sauf quand les parts
    portent un quart : une garde alternée, on ne juge pas."""
    if personnes_a_charge is None or not parts_plausibles(parts):
        return True
    if alternes is None:
        if abs(float(parts) * 2 - round(float(parts) * 2)) > 1e-6:
            return True
        alternes = 0
    minimum = parts_minimales(int(personnes_a_charge), couple=couple, alternes=alternes, sans_part=sans_part)
    return float(parts) + 1e-6 >= minimum


def impot_confondu(impot, autres: dict) -> str | None:
    """La rubrique dont l'impôt net a le montant exact, ou None (zéro ne confond rien)."""
    if impot is None or float(impot) == 0:
        return None
    return next(
        (nom for nom, valeur in autres.items() if valeur is not None and float(valeur) == float(impot)),
        None,
    )


# DES REVENUS DE CAPITAUX MOBILIERS QUE LE REVENU FISCAL DE RÉFÉRENCE NE PORTE PAS (cas
# vu : 1 511 838 EUR lus sur l'avis d'un foyer à 55 252 EUR de revenu brut
# global). LA RÈGLE FISCALE : le revenu fiscal de référence (art. 1417, IV, 1° du CGI) est le
# revenu net imposable majoré des revenus soumis au prélèvement forfaitaire unique (1 de
# l'art. 200 A) et, à l'option pour le barème, de l'abattement de 40 % sur les dividendes
# (2° du 3 de l'art. 158) : les capitaux mobiliers y sont donc toujours, bruts. Le revenu BRUT
# GLOBAL, lui, ne les porte qu'à l'option pour le barème (case 2OP) : au prélèvement
# forfaitaire, un foyer peut toucher bien plus de dividendes que son revenu brut global, ce
# dernier ne se compare donc pas. Ce qui peut laisser le revenu fiscal de référence un peu
# sous les capitaux mobiliers lus : la CSG déductible (6,8 %, au barème) et l'abattement des
# produits d'assurance-vie (9 200 EUR au plus pour un couple, art. 125-0 A) ; d'où la marge.
# Un déficit global imputé au barème peut descendre plus bas : la valeur écartée reste
# lisible et adoptable d'un clic, rien n'est perdu.
MARGE_RCM_SUR_RFR = 1.1
ABATTEMENT_ASSURANCE_VIE_MAX = 9_200.0


def rcm_plausibles(rcm, revenu_fiscal_reference) -> bool:
    """Les revenus de capitaux mobiliers lus tiennent-ils dans le revenu fiscal de référence
    du même avis (marge de la CSG déductible et de l'abattement d'assurance-vie) ? Sans l'un
    des deux, ou un revenu fiscal de référence nul ou négatif (mal lu), rien ne se juge."""
    try:
        valeur, rfr = float(rcm), float(revenu_fiscal_reference)
    except (TypeError, ValueError):
        return True
    if rfr <= 0:
        return True
    return valeur <= rfr * MARGE_RCM_SUR_RFR + ABATTEMENT_ASSURANCE_VIE_MAX
