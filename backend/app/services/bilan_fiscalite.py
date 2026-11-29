"""LES REVENUS DU FOYER ET LA TMI RETENUS, pour le bilan imprimé.

Jumelle de l'écran (`frontend/src/lib/impot-revenu.ts`, `basesDuFoyer`,
`revenusDuFoyerCalcules` ; `pages/FicheClient.tsx`, `tmiSaisie`) :

- « Revenus du foyer » remplace le revenu fiscal
  de référence à l'écran. C'est le total de la colonne de « Revenus » (nets
  avant impôt et avant abattement ; un loyer au brut, au micro comme au réel),
  un total calculé jamais modifié à la main : l'ancienne saisie
  (`revenusFoyer`) n'est plus lue, ni le RFR stocké.
- La TMI retenue (imprimée, documents de conformité) est celle que le
  CGP saisit depuis l'avis d'imposition, rien d'autre : une erreur de calcul
  se retrouverait dans un document signé. `tmi_calculee` reste la tranche du
  barème (`revenus.bareme_ir_1_part`) où tombe le quotient (base du barème,
  PFU à part, moins les déductions en cours, divisée par les parts retenues,
  `parts_retenues`, celles de l'écran), quotient PLAFONNÉ (CGI art. 197-2) :
  jumelle de l'estimation indicative de l'écran (`tmiCalculee`), elle n'est
  lue par aucun document.
"""

from typing import Any

from app.services import bilan_revenus
from app.services.montants import depuis_saisie

# Jumelle de `CATEGORIES_PFU_PAR_DEFAUT` (`lib/bilan-revenus.ts`) : une ligne
# sans régime, dans une de ces catégories, va au PFU. Un
# rachat d'assurance-vie aussi, hors barème (il ne compte pas en entier au
# barème).
CATEGORIES_PFU_PAR_DEFAUT = (
    bilan_revenus.RCM_DIVIDENDES,
    bilan_revenus.RCM_INTERETS,
    bilan_revenus.PLUS_VALUES,
    bilan_revenus.RACHATS_ASSURANCE_VIE,
)


def _au_pfu(detail: dict[str, Any]) -> bool:
    regime = detail.get("regime")
    return regime == "pfu" or (not regime and detail.get("categorie") in CATEGORIES_PFU_PAR_DEFAUT)


def revenus_du_foyer_calcules(revenus: dict[str, Any]) -> float:
    """La somme des revenus nets avant impôt et avant abattement, le total de
    la colonne de « Revenus » (`bilan_revenus.net_du_revenu`), exonérés compris.

    Le capital d'un rachat d'assurance-vie n'est pas un revenu. Seule sa part
    imposable compte, si elle est saisie ; sinon rien. Jumelle de `revenusDuFoyerCalcules`."""
    total = 0.0
    for detail in revenus.get("lignes", []):
        if detail.get("categorie") != bilan_revenus.RACHATS_ASSURANCE_VIE:
            total += detail.get("net", 0)
        elif detail.get("imposable_estime") is False:
            total += detail.get("imposable", 0)
    return total


def bases_du_foyer(
    fiche: dict[str, Any], revenus: dict[str, Any]
) -> tuple[float, float, bool]:
    """(base du barème, base du PFU, déductions à retrancher) : les lignes de
    « Revenus », sinon (fiche d'avant sans ligne) le RFR stocké, déjà net des
    déductions."""
    bareme = 0.0
    pfu = 0.0
    for detail in revenus.get("lignes", []):
        if _au_pfu(detail):
            pfu += detail.get("imposable", 0)
        else:
            bareme += detail.get("imposable", 0)
    if bareme + pfu > 0:
        return bareme, pfu, True
    return max(depuis_saisie(fiche.get("revenuFiscalReference")), 0.0), 0.0, False


def _deductions_en_cours(fiche: dict[str, Any], annee: int) -> float:
    """Les déductions saisies, sans celles échues (jumelle de `totalNiches`)."""
    total = 0.0
    for ligne in fiche.get("dispositifsDeductions") or []:
        if not isinstance(ligne, dict):
            continue
        fin = str(ligne.get("anneeFin") or "").strip()
        if fin and (not fin.isdigit() or int(fin) < annee):
            continue
        total += depuis_saisie(ligne.get("montant"))
    return total


# Jumelle de `SITUATIONS_DEUX_PARTS` (`lib/parts-fiscales.ts`) : le foyer
# fiscal commun, deux parts de base. Une seule liste, portée par
# `bilan_revenus` (le plafond des salaires du « foyer »).
SITUATIONS_DEUX_PARTS = bilan_revenus.SITUATIONS_DEUX_PARTS


def _impot_au_bareme(base: float, parts: float, tranches: list[dict[str, Any]]) -> float:
    """L'impôt du barème à `parts` parts, sans décote ni réduction : un
    intermédiaire pour savoir si le plafonnement joue, jamais un impôt
    affiché."""
    quotient = base / parts
    impot = 0.0
    bas = 0.0
    for tranche in tranches:
        borne = tranche.get("jusqu_a_euros")
        haut = float("inf") if borne is None else float(borne)
        if quotient > bas:
            impot += (min(quotient, haut) - bas) * float(tranche.get("taux_pct", 0)) / 100.0
        bas = haut
        if quotient <= haut:
            break
    return impot * parts


def _enfants_a_charge(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        e for e in (fiche.get("enfants") or [])
        if isinstance(e, dict) and e.get("aCharge") and (e.get("lien") or "enfant") == "enfant"
    ]


def _parts_des_enfants(enfants: list[dict[str, Any]]) -> float:
    """Les parts que donnent les enfants à charge (CGI art. 194 I) : une
    demi-part pour chacun des deux premiers rangs, une part ensuite, moitié en
    résidence alternée (l'alterné après les exclusifs), plus une demi-part (un
    quart en alternance) par enfant invalide. Jumelle de `partsFiscales`
    (`lib/parts-fiscales.ts`) sans les déclarants."""
    par_rang = [e for e in enfants if not e.get("gardeAlternee")] + [
        e for e in enfants if e.get("gardeAlternee")
    ]
    parts = 0.0
    for rang, enfant in enumerate(par_rang):
        entier = 0.5 if rang < 2 else 1.0
        parts += entier / 2 if enfant.get("gardeAlternee") else entier
    parts += sum(0.25 if e.get("gardeAlternee") else 0.5 for e in enfants if e.get("handicap"))
    return parts


# Au-delà, une saisie n'est pas un nombre de parts (faute de frappe) : la
# borne des supports R1. Jumelle de `PARTS_SAISIES_MAX` (`lib/parts-fiscales`).
PARTS_SAISIES_MAX = 50.0


def _declarants_handicapes(fiche: dict[str, Any]) -> int:
    """Les déclarants dont la case « situation de handicap » est cochée : le
    premier, et le second dans un couple soumis à imposition commune. En foyer,
    le bloc du conjoint est celui de SA fiche (`donnees_bilan.
    _etat_civil_des_membres`), comme l'écran le lit (`handicapDuConjoint`).
    Jumelle de `declarantsHandicapesDeLaFiche` (`lib/parts-fiscales`)."""
    couple = str(fiche.get("situationMatrimoniale") or "").strip() in SITUATIONS_DEUX_PARTS
    premier, second = fiche.get("personne1"), fiche.get("personne2")
    return (1 if isinstance(premier, dict) and premier.get("handicap") else 0) + (
        1 if couple and isinstance(second, dict) and second.get("handicap") else 0
    )


def parts_calculees(fiche: dict[str, Any]) -> float:
    """Les parts de l'état civil (CGI art. 194), celles que
    l'écran montre en « Nombre de parts (calculé) ». Jumelle de `partsFiscales`
    (`lib/parts-fiscales`) : 2 parts de base pour un couple soumis à imposition
    commune ou un veuf avec enfant à charge, 1 sinon ; les enfants à charge
    (`_parts_des_enfants`) ; parent isolé +0,5, +0,25 si tous ses enfants sont
    en résidence alternée ; une demi-part par déclarant handicapé."""
    situation = str(fiche.get("situationMatrimoniale") or "").strip()
    en_couple = situation in SITUATIONS_DEUX_PARTS
    enfants = _enfants_a_charge(fiche)
    veuf_avec_enfant = situation == "Veuf(ve)" and bool(enfants)
    parts = 2.0 if en_couple or veuf_avec_enfant else 1.0
    parts += _parts_des_enfants(enfants)
    if fiche.get("parentIsole") and not en_couple and not veuf_avec_enfant and enfants:
        parts += 0.5 if any(not e.get("gardeAlternee") for e in enfants) else 0.25
    return parts + 0.5 * _declarants_handicapes(fiche)


def parts_retenues(fiche: dict[str, Any]) -> float:
    """Les parts que l'écran retient et que le bilan imprimé recalcule :
    celles saisies depuis l'avis, sinon celles de l'état civil. Le `nbParts`
    stocké n'est pas lu : sur les fiches anciennes, il ignore la case du
    handicap du conjoint, et rien ne le réécrit. Jumelle de
    `partsRetenuesDeLaFiche` (`lib/parts-fiscales`)."""
    saisies = depuis_saisie(fiche.get("nbPartsSaisi"))
    return saisies if 0 < saisies <= PARTS_SAISIES_MAX else parts_calculees(fiche)


def _parts_de_base(fiche: dict[str, Any], parts: float) -> float:
    """2 pour le couple soumis à imposition commune, 1 sinon (veuf compris).
    Sans situation saisie (sinon le plafonnement ne joue
    plus), lues dans les parts écrites : ce qui reste, parts des enfants à
    charge et du déclarant invalide retirées ; 2 ou plus, un couple. Jumelle de
    `partsDeBaseDuFoyer` (`lib/parts-fiscales.ts`)."""
    situation = str(fiche.get("situationMatrimoniale") or "").strip()
    if situation:
        return 2.0 if situation in SITUATIONS_DEUX_PARTS else 1.0
    personne1 = fiche.get("personne1")
    invalide = 0.5 if isinstance(personne1, dict) and personne1.get("handicap") else 0.0
    reste = parts - _parts_des_enfants(_enfants_a_charge(fiche)) - invalide
    return 2.0 if reste >= 2 else 1.0


def _plafonnement(
    fiche: dict[str, Any], parts: float, parametres: dict[str, Any]
) -> tuple[float, float] | None:
    """(parts de base, plafond de l'avantage) du foyer, ou None quand rien ne
    dépasse les parts de base. Jumelle de `plafonnementDuQuotient`
    (`lib/parts-fiscales.ts`)."""
    reglage = parametres.get("revenus", {}).get("plafonnement_quotient_familial") or {}
    demi_part = depuis_saisie(reglage.get("demi_part_euros"))
    if demi_part <= 0:
        return None
    situation = str(fiche.get("situationMatrimoniale") or "").strip()
    enfants = _enfants_a_charge(fiche)
    # CGI art. 197 I 2 : 2 parts de base pour le seul couple, 1 pour un veuf
    # même avec enfant (ses 2 parts de l'art. 194 ne valent pas au plafond).
    # Sans situation : lues dans les parts (`_parts_de_base`).
    base = _parts_de_base(fiche, parts)
    en_couple = base == 2.0
    veuf_avec_enfant = situation == "Veuf(ve)" and bool(enfants)
    if parts <= base:
        return None
    plafond = (parts - base) * 2 * demi_part
    # Réductions complémentaires, dues quand le plafond joue : elles relèvent
    # d'autant l'avantage au-delà duquel la tranche change (brochure IR
    # 2026). Veuf avec enfant : sa part supplémentaire.
    # Invalidité : chaque demi-part d'un déclarant ou d'un enfant à charge
    # invalide, moitié en résidence alternée.
    if veuf_avec_enfant:
        plafond += depuis_saisie(reglage.get("veuf_euros"))
    invalidite = depuis_saisie(reglage.get("invalidite_euros"))
    if invalidite > 0:
        # Le second déclarant selon la situation saisie, comme l'écran
        # (`declarantsHandicapes`, `FicheClient.tsx`).
        couple_saisi = situation in SITUATIONS_DEUX_PARTS
        declarants = [fiche.get("personne1")] + ([fiche.get("personne2")] if couple_saisi else [])
        demi_parts = sum(1.0 for p in declarants if isinstance(p, dict) and p.get("handicap"))
        demi_parts += sum(0.5 if e.get("gardeAlternee") else 1.0 for e in enfants if e.get("handicap"))
        plafond += demi_parts * invalidite
    # La part du premier enfant d'un parent isolé a son propre plafond
    # (une part pleine, une demi-part s'il n'est qu'en résidence alternée).
    if fiche.get("parentIsole") and not en_couple and not veuf_avec_enfant and enfants:
        parent_isole = depuis_saisie(reglage.get("parent_isole_euros"))
        part_du_premier = 1.0 if any(not e.get("gardeAlternee") for e in enfants) else 0.5
        if parent_isole > 0:
            plafond += part_du_premier * (parent_isole - 2 * demi_part)
    return base, plafond


def tmi_calculee(
    fiche: dict[str, Any], revenus: dict[str, Any], parametres: dict[str, Any], annee: int
) -> float | None:
    """La tranche du barème où tombe le quotient familial ; None sans revenu."""
    bareme, pfu, avant_deductions = bases_du_foyer(fiche, revenus)
    if bareme + pfu <= 0:
        return None
    deductions = _deductions_en_cours(fiche, annee) if avant_deductions else 0.0
    base = max(bareme - deductions, 0.0)
    tranches = parametres.get("revenus", {}).get("bareme_ir_1_part") or []
    # Les parts de l'écran (`partsRetenuesDeLaFiche`, l'escalier des parts) :
    # saisies depuis l'avis, sinon l'état civil ; jamais le `nbParts` stocké,
    # périmé sur les fiches d'avant.
    parts = parts_retenues(fiche)
    if base <= 0 or not tranches:
        return None
    quotient = base / parts
    plafonnement = _plafonnement(fiche, parts, parametres)
    if plafonnement is not None:
        parts_de_base, plafond = plafonnement
        avantage = _impot_au_bareme(base, parts_de_base, tranches) - _impot_au_bareme(
            base, parts, tranches
        )
        if avantage > plafond:
            quotient = base / parts_de_base
    for tranche in tranches:
        borne = tranche.get("jusqu_a_euros")
        if borne is None or quotient <= borne:
            return float(tranche.get("taux_pct", 0))
    return None


def tmi_retenue(fiche: dict[str, Any]) -> str | None:
    """La TMI saisie, en texte sans son signe (« 41 ») ; None sans
    saisie, jamais la calculée."""
    saisie = str(fiche.get("tmi") or "").strip().rstrip("%").strip()
    return saisie or None
