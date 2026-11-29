/**
 * LES BASES DE L'IMPÔT SUR LE REVENU : revenus
 * du foyer, part au barème et part au PFU, tranches du barème. Barème et
 * abattements viennent des paramètres du bilan, mis à jour chaque année après
 * la loi de finances.
 *
 * Pas d'impôt recalculé ici : avec dividendes et prélèvements sociaux, il
 * risquait d'être faux devant le client. L'impôt se reprend de l'avis
 * d'imposition. Une estimation existe, à l'écran seulement, « projection non contractuelle »
 * (`lib/estimation-impot.ts`).
 */
import { CATEGORIES_PFU_PAR_DEFAUT, RACHATS_ASSURANCE_VIE, type TrancheBaremeIR } from "@/lib/bilan-revenus";

/** Dividendes, intérêts et plus-values
 *  mobilières sont au PFU par défaut (31,4 % depuis 2026) et ne passent pas au
 *  barème. Sépare la base du barème de celle du PFU, d'après le régime de chaque
 *  ligne ; une ligne d'avant SANS régime, dans une de ces catégories, va au PFU
 *  (`CATEGORIES_PFU_PAR_DEFAUT`), seule l'option « barème » l'en sort. */
export function separerPfu(
  lignes: { ligne: { regime?: string | null; categorie?: string }; imposable: number }[],
): { baremeBase: number; pfuBase: number } {
  let baremeBase = 0;
  let pfuBase = 0;
  for (const { ligne, imposable } of lignes) {
    if (estAuPfu(ligne)) pfuBase += imposable;
    else baremeBase += imposable;
  }
  return { baremeBase, pfuBase };
}

/** Une ligne au PFU : son régime, sinon sa catégorie (`separerPfu`). */
export function estAuPfu(ligne: { regime?: string | null; categorie?: string }): boolean {
  return ligne.regime === "pfu" || (!ligne.regime && CATEGORIES_PFU_PAR_DEFAUT.has(ligne.categorie ?? ""));
}

type DetailImposable = {
  ligne: { regime?: string | null; categorie?: string };
  imposable: number;
  abattement: { base_imposable: number; montant: number };
};

/** « Revenus du foyer » : la somme des revenus nets avant impôt et avant
 *  abattement, le total de la colonne de « Revenus » (`netDuRevenu`) et de son
 *  en-tête. Plus
 *  l'assiette de l'abattement (un loyer au réel y entrait brut, ses charges
 *  comptées en abattement). Jumelle de
 *  `services/bilan_fiscalite.revenus_du_foyer_calcules`.
 *
 *  Le capital d'un rachat
 *  d'assurance-vie n'est pas un revenu. Seule sa part imposable compte, si
 *  elle est saisie ; sinon rien. */
export function revenusDuFoyerCalcules(
  details: { net: number; ligne?: { categorie?: string }; imposable?: number; imposableEstime?: boolean }[],
): number {
  return details.reduce((total, d) => {
    if (d.ligne?.categorie !== RACHATS_ASSURANCE_VIE) return total + d.net;
    return total + (d.imposableEstime === false ? d.imposable ?? 0 : 0);
  }, 0);
}

/** Les bases de l'impôt depuis les lignes de « Revenus », abattements
 *  appliqués ligne à ligne ; une fiche d'avant sans ligne : le revenu fiscal de
 *  référence stocké, déjà net des déductions (`avantDeductions` faux). Aucun
 *  « Revenus du foyer » saisi ne prime.
 *  Jumelle de `services/bilan_fiscalite.bases_du_foyer`. */
export function basesDuFoyer({ details, rfrHistorique }: {
  details: DetailImposable[];
  rfrHistorique: number;
}): { baremeBase: number; pfuBase: number; avantDeductions: boolean } {
  const { baremeBase, pfuBase } = separerPfu(details);
  if (baremeBase + pfuBase > 0) return { baremeBase, pfuBase, avantDeductions: true };
  return { baremeBase: Math.max(rfrHistorique, 0), pfuBase: 0, avantDeductions: false };
}

/** La part du revenu imposable au barème qui
 *  tombe dans chaque tranche, POUR LE FOYER : le quotient (revenu / parts) se
 *  découpe dans le barème, chaque part se remultiplie par le nombre de parts.
 *  Toutes les tranches du barème, dans son ordre, même vides. */
export function repartitionParTranche(
  revenuImposable: number, parts: number, tranches: TrancheBaremeIR[],
): { tauxPct: number; montant: number }[] {
  const n = parts > 0 ? parts : 1;
  const quotient = Math.max(revenuImposable, 0) / n;
  let bas = 0;
  return tranches.map((t) => {
    const haut = t.jusqu_a_euros ?? Infinity;
    const dedans = Math.max(Math.min(quotient, haut) - bas, 0);
    bas = haut;
    return { tauxPct: t.taux_pct, montant: dedans * n };
  });
}
