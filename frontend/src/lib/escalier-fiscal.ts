/**
 * L'escalier du barème de l'impôt sur le revenu, un calcul de
 * SENSIBILISATION : affiché dans l'outil avec la mention « Estimation
 * indicative », jamais repris dans le bilan signé ni les documents de
 * conformité (ils lisent l'impôt et la TMI saisis).
 *
 * Base : le revenu imposable saisi depuis l'avis d'imposition, sinon estimé.
 * Seuils du barème × parts (règle simple : × 1, × 2, × 2,5) ;
 * l'écran passe les parts du quotient (`partsDuQuotient`) : quotient plafonné
 * (CGI art. 197-2), seuils et TMI suivent les parts de base.
 *
 * Le barème vient des paramètres du bilan (`revenus.bareme_ir_1_part`), réglé
 * chaque année par l'administrateur de la plateforme ; jamais en dur.
 */
import type { TrancheBaremeIR } from "@/lib/bilan-revenus";
import { partsDuQuotient } from "@/lib/bilan-fiscalite";
import { montantEnNombre } from "@/lib/formats";

export type MarcheEscalier = {
  tauxPct: number;
  /** Seuils de la tranche POUR LE FOYER (seuils du barème × parts). */
  seuilBas: number;
  seuilHaut: number | null;
  /** Revenu imposé dans la tranche, écrit au-dessus de la marche (largeur égale). */
  montant: number;
  /** Le revenu entre dans la tranche ; une tranche non atteinte se dessine en pointillé. */
  atteinte: boolean;
  /** La tranche marginale (TMI estimée), mise en avant. */
  tmi: boolean;
};

export function escalierFiscal(
  revenuImposable: number, parts: number, tranches: TrancheBaremeIR[],
): { marches: MarcheEscalier[]; tmiEstimeePct: number | null } {
  const n = parts > 0 ? parts : 1;
  const revenu = Math.max(revenuImposable, 0);
  let bas = 0;
  const marches = tranches.map((t, rang) => {
    const haut = t.jusqu_a_euros == null ? null : t.jusqu_a_euros * n;
    const montant = Math.max(Math.min(revenu, haut ?? Infinity) - bas, 0);
    /* La première tranche est toujours atteinte : un revenu nul y tombe. */
    const marche = { tauxPct: t.taux_pct, seuilBas: bas, seuilHaut: haut, montant, atteinte: rang === 0 || montant > 0, tmi: false };
    bas = haut ?? bas;
    return marche;
  });
  const marginale = marches.filter((m) => m.atteinte).pop();
  if (marginale) marginale.tmi = true;
  return { marches, tmiEstimeePct: marginale?.tauxPct ?? null };
}

/** Le revenu imposable saisi (clé `revenuImposable` de la fiche) ; absent,
 *  vide ou sans chiffre : `null`, l'escalier montre son état vide. */
export function revenuImposableSaisi(saisie: string | null | undefined): number | null {
  if (saisie == null || !/\d/.test(String(saisie))) return null;
  return montantEnNombre(saisie);
}

const pct = (taux: number) => `${String(taux).replace(".", ",")}\xa0%`;

/** « TMI saisie 30 %, estimation 41 % : à vérifier » quand la TMI saisie
 *  (« 30% », valeur stockée de la fiche) diffère de l'estimation ; rien sans
 *  TMI saisie ni estimation. */
export function alerteTmi(tmiSaisie: string | null | undefined, tmiEstimeePct: number | null): string | null {
  if (tmiEstimeePct == null) return null;
  const saisie = parseFloat((tmiSaisie ?? "").replace(",", "."));
  if (!Number.isFinite(saisie) || saisie === tmiEstimeePct) return null;
  return `TMI saisie ${pct(saisie)}, estimation ${pct(tmiEstimeePct)} : à vérifier`;
}

/** La tranche que l'escalier met en avant, aux mêmes parts que lui (celles du
 *  quotient, `partsDuQuotient`) ; `null` sans revenu imposable ni barème. */
export function tmiDuBareme(
  revenuImposable: number | null, parts: number, tranches: TrancheBaremeIR[],
  plafonnement: { partsDeBase: number; plafond: number } | null = null,
): number | null {
  if (revenuImposable == null || tranches.length === 0) return null;
  return escalierFiscal(revenuImposable, partsDuQuotient(revenuImposable, parts, tranches, plafonnement), tranches)
    .tmiEstimeePct;
}

/** Sous la TMI, « Barème estimé : 30 % »,
 *  une aide qui ne remplit pas le champ (la TMI se saisit, jamais
 *  calculée). Rien sans estimation, ni quand la TMI saisie la vaut déjà, ni
 *  quand l'alerte sous le barème (`alerteTmi`, revenu imposable saisi) dit
 *  déjà l'écart. */
export function aideTmiDuBareme(
  tmiSaisie: string | null | undefined, tmiEstimeePct: number | null, revenuSaisi: boolean,
): string | null {
  if (tmiEstimeePct == null) return null;
  const saisie = parseFloat((tmiSaisie ?? "").replace(",", "."));
  if (Number.isFinite(saisie) && (saisie === tmiEstimeePct || revenuSaisi)) return null;
  return `Barème estimé : ${pct(tmiEstimeePct)}`;
}
