/**
 * L'outil estime quand rien n'est saisi. Deux estimations de l'étiquette
 * « Fiscalité », toujours affichées avec leur mention (« projection non
 * contractuelle » sous le revenu imposable, « indicatif » dans le libellé de
 * l'impôt) et jamais imprimées : le bilan signé et les documents lisent les
 * saisies de l'avis (revenu imposable, TMI, impôt sur le revenu).
 *
 * - Revenu imposable estimé : le régime de chaque revenu appliqué ligne à ligne
 *   par `lib/bilan-revenus` (10 % sur les salaires, micro-foncier, micro-BIC,
 *   réel = loyers moins charges déductibles), revenus au PFU à part, moins les
 *   déductions en cours (dont les versements PER). Saisi depuis l'avis,
 *   c'est le revenu imposable saisi qui sert.
 * - Impôt estimé : le barème au revenu imposable retenu, aux parts retenues,
 *   quotient familial plafonné (CGI art. 197-2, `plafonnementDuQuotient`).
 *
 * - Décote : sous le seuil de
 *   l'impôt brut, montant moins 45,25 % de l'impôt brut, après le
 *   plafonnement du quotient. Revenus 2025 (aide-mémoire DGFiP, brochure IR
 *   2026, note 69) : 897 € sous 1 982 € pour une personne seule, 1 483 € sous
 *   3 277 € pour un couple soumis à imposition commune.
 *
 * Paramètres : barème et décote (`revenus.bareme_ir_1_part`,
 * `revenus.decote`, niveau plateforme), abattements et plafonnement du
 * quotient, tous lus dans les paramètres du bilan ; aucune constante fiscale
 * ici.
 * Limite connue : ni réductions et crédits d'impôt, ni impôt au PFU (12,8 %),
 * ni contribution sur les hauts revenus. Plafond : un impôt estimé trop haut
 * pour un foyer qui a des réductions. Évolution possible : réductions dans
 * les paramètres du bilan.
 */
import { impotAuBareme } from "@/lib/bilan-fiscalite";
import {
  BA, BIC, BNC, FONCIERS, LOCATION_MEUBLES, PENSIONS_RETRAITES, RCM_DIVIDENDES, RCM_INTERETS,
  REMUNERATION_GERANCE, TRAITEMENTS_SALAIRES, type TrancheBaremeIR,
} from "@/lib/bilan-revenus";
import { euros, montantEnNombre } from "@/lib/formats";
import { estAuPfu, separerPfu } from "@/lib/impot-revenu";
import { attributionDeLaLigne } from "@/lib/versements-per";

export const MENTION_PROJECTION = "projection non contractuelle";

/** Les déductions du revenu global en cours (liste « Déductions »), sans celles
 *  échues. Jumelle de `services/bilan_fiscalite._deductions_en_cours`. */
export function deductionsEnCours(
  lignes: { montant: string; anneeFin: string }[], annee = new Date().getFullYear(),
): number {
  return lignes
    .filter((l) => !l.anneeFin || Number(l.anneeFin) >= annee)
    .reduce((total, l) => total + montantEnNombre(l.montant), 0);
}

/** Les déductions en cours, chaque ligne « Versements
 *  PER » bornée par le plafond disponible de SON titulaire quand il est
 *  saisi (carte « Plafond d'épargne retraite », cumul des quatre années) ; sans
 *  plafond saisi, rien ne borne. Un titulaire, un plafond : ses lignes
 *  s'additionnent avant la borne. `plafondDuTitulaire` rend null quand rien
 *  n'est saisi pour cette attribution (ou pour une ligne « Commun »).
 *  Limite connue : ni mutualisation des plafonds du couple (case 6QR), ni plafond
 *  pour une ligne « Versements PER » saisie à la main. Plafond : la déduction
 *  du foyer peut être sous-estimée d'autant ; évolution possible : la mutualisation. */
export function deductionsRetenues(
  lignes: { montant: string; anneeFin: string; remplace?: string }[],
  plafondDuTitulaire: (attribution: string) => number | null,
  annee = new Date().getFullYear(),
): number {
  const enCours = lignes.filter((l) => !l.anneeFin || Number(l.anneeFin) >= annee);
  const parTitulaire = new Map<string, number>();
  let total = 0;
  for (const ligne of enCours) {
    const attribution = attributionDeLaLigne({ dispositif: "", ...ligne });
    if (attribution === null) { total += montantEnNombre(ligne.montant); continue; }
    parTitulaire.set(attribution, (parTitulaire.get(attribution) ?? 0) + montantEnNombre(ligne.montant));
  }
  for (const [attribution, verse] of parTitulaire) {
    const plafond = plafondDuTitulaire(attribution);
    total += plafond === null ? verse : Math.min(verse, Math.max(plafond, 0));
  }
  return total;
}

/** Le revenu imposable au barème estimé ; `null` sans aucun revenu. */
export function revenuImposableEstime(
  details: { ligne: { regime?: string | null; categorie?: string }; imposable: number }[],
  deductions: number,
): number | null {
  if (details.length === 0) return null;
  return Math.max(separerPfu(details).baremeBase - deductions, 0);
}

/** Les familles du détail, dans l'ordre affiché. Le libellé des
 *  salaires et des pensions dit ce qui a été retranché : l'abattement de 10 %,
 *  ou les frais réels quand toutes leurs lignes en sont. */
const FAMILLES: { categories: string[]; libelle: string; apres?: boolean }[] = [
  { categories: [TRAITEMENTS_SALAIRES, REMUNERATION_GERANCE], libelle: "Salaires", apres: true },
  { categories: [PENSIONS_RETRAITES, "pension_alimentaire"], libelle: "Pensions", apres: true },
  /* Les loyers nus, saisis ou remontés des biens, chacun à son régime : 70 %
     au micro-foncier, loyers moins charges déductibles au réel. */
  { categories: [FONCIERS], libelle: "Revenus fonciers" },
  /* Un loyer meublé remonte en BIC : un bénéfice, pas un revenu foncier. */
  { categories: [BIC, BNC, BA, LOCATION_MEUBLES], libelle: "Bénéfices (BIC, BNC, BA)" },
  { categories: [RCM_DIVIDENDES, RCM_INTERETS], libelle: "Revenus de capitaux mobiliers" },
];

/** Le détail du revenu imposable estimé
 *  (`revenuImposableEstime`), en petit sous l'estimation : chaque famille de
 *  revenus au barème, à son imposable (régime de chaque ligne appliqué), puis
 *  les déductions retenues, en négatif. Le PFU reste à part, comme dans
 *  l'estimation ; une famille à zéro ne s'écrit pas. Avant le plancher à zéro
 *  de l'estimation : des déductions qui dépassent les revenus se lisent. */
export function detailDuRevenuImposable(
  details: { ligne: { regime?: string | null; categorie?: string }; imposable: number; abattement?: { methode: string } }[],
  deductions: number,
): { libelle: string; montant: number }[] {
  const auBareme = details.filter((d) => !estAuPfu(d.ligne));
  const rangees: { libelle: string; montant: number }[] = [];
  const classees = new Set<string>();
  for (const famille of FAMILLES) {
    const lignes = auBareme.filter((d) => famille.categories.includes(d.ligne.categorie ?? ""));
    famille.categories.forEach((c) => classees.add(c));
    const montant = lignes.reduce((t, d) => t + d.imposable, 0);
    if (montant === 0) continue;
    const fraisReels = lignes.every((d) => d.abattement?.methode === "frais_reels");
    const libelle = famille.apres ? `${famille.libelle} après ${fraisReels ? "frais réels" : "abattement"}` : famille.libelle;
    rangees.push({ libelle, montant });
  }
  const autres = auBareme.filter((d) => !classees.has(d.ligne.categorie ?? "")).reduce((t, d) => t + d.imposable, 0);
  if (autres !== 0) rangees.push({ libelle: "Autres revenus", montant: autres });
  if (deductions > 0) rangees.push({ libelle: "Déductions", montant: -deductions });
  return rangees;
}

/** Les éléments du détail, chacun suivi de son point médian (collé par une
 *  espace insécable, pour qu'aucune ligne n'en commence) : l'écran les rend
 *  insécables un à un. Un tiret simple devant un montant retranché, jamais le
 *  moins typographique d'`Intl`. */
export function elementsDuDetail(rangees: { libelle: string; montant: number }[]): string[] {
  return rangees.map((r, i) => `${r.libelle} ${r.montant < 0 ? `-${euros(-r.montant)}` : euros(r.montant)}${i < rangees.length - 1 ? "\xa0·" : ""}`);
}

/** « Salaires après abattement 70 020 € · Revenus fonciers 9 200 € ·
 *  Déductions -5 000 € ». */
export function detailEnTexte(rangees: { libelle: string; montant: number }[]): string {
  return elementsDuDetail(rangees).join(" ");
}

/** Le réglage de la décote (`revenus.decote` des paramètres du bilan). */
export type ReglageDecote = {
  seuil_celibataire_euros?: number; seuil_couple_euros?: number;
  montant_celibataire_euros?: number; montant_couple_euros?: number; taux_pct?: number;
};

export type Decote = { seuil: number; montant: number; tauxPct: number };

/** La décote du foyer, celle du couple soumis à imposition commune ou
 *  celle d'une personne seule ; `null` sans réglage complet. */
export function decoteDuFoyer(reglage: ReglageDecote | undefined, couple: boolean): Decote | null {
  const seuil = Number(couple ? reglage?.seuil_couple_euros : reglage?.seuil_celibataire_euros);
  const montant = Number(couple ? reglage?.montant_couple_euros : reglage?.montant_celibataire_euros);
  const tauxPct = Number(reglage?.taux_pct);
  return seuil > 0 && montant > 0 && tauxPct > 0 ? { seuil, montant, tauxPct } : null;
}

/** L'impôt du barème, arrondi à l'euro, quotient familial plafonné :
 *  quand l'avantage des parts au-delà des parts de base dépasse le plafond,
 *  l'impôt est celui des parts de base moins le plafond. Puis la décote,
 *  sur l'impôt brut ainsi plafonné, quand il est sous le seuil. */
export function impotEstime(
  revenuImposable: number, parts: number, tranches: TrancheBaremeIR[],
  plafonnement: { partsDeBase: number; plafond: number } | null,
  decote: Decote | null = null,
): number {
  const revenu = Math.max(revenuImposable, 0);
  const n = parts > 0 ? parts : 1;
  let impot = impotAuBareme(revenu, n, tranches);
  if (plafonnement && n > plafonnement.partsDeBase) {
    const sansParts = impotAuBareme(revenu, plafonnement.partsDeBase, tranches);
    if (sansParts - impot > plafonnement.plafond) impot = sansParts - plafonnement.plafond;
  }
  if (decote && impot < decote.seuil) {
    impot = Math.max(impot - Math.max(decote.montant - (decote.tauxPct / 100) * impot, 0), 0);
  }
  return Math.round(impot);
}
