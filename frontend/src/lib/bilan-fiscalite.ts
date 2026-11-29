/**
 * LES CALCULS DE L'ÉTIQUETTE « FISCALITÉ ». Des repères pour le conseiller,
 * jamais un calcul d'impôt : il garde la main sur tout ce qui s'en déduit.
 */
import type { TrancheBaremeIR } from "@/lib/bilan-revenus";

/** Le plafonnement global des niches fiscales, par an. */
const PLAFOND_NICHES_EUROS = 10000;

/** Plafond majoré à 18 000 € pour les réductions outre-mer (Girardin) et les
 *  Sofica (CGI art. 200-0 A, 1 ; service-public.gouv.fr F31179). */
const PLAFOND_NICHES_OUTRE_MER_EUROS = 18000;

/** La réduction Girardin industriel (CGI art. 199 undecies B) n'entre dans le
 *  plafonnement que pour 44 % de son montant (CGI art. 200-0 A, 1 ;
 *  BOI-IR-LIQ-20-20-10), pas à 100 %.
 *  raccourci: 44 % pour toute ligne « Girardin » ; plafond : le taux de 34 %
 *  (investissement agréé) et celui du logement social ne se distinguent pas,
 *  faute de sous-type sur la ligne ; upgrade : un sous-type Girardin. */
const PART_RETENUE = new Map<string, number>([["Girardin", 0.44]]);

/** Le plafond de la jauge : 18 000 € dès qu'une réduction outre-mer en cours
 *  s'y trouve, 10 000 € sinon.
 *  raccourci: la sous-limite de 10 000 € des autres niches sous le plafond
 *  majoré n'a pas sa propre jauge ; upgrade : deux jauges. */
export function plafondDesNiches(lignes: LigneDispositif[], annee = new Date().getFullYear()): number {
  return lignes.some((l) => PART_RETENUE.has(l.dispositif) && (!l.anneeFin || Number(l.anneeFin) >= annee))
    ? PLAFOND_NICHES_OUTRE_MER_EUROS : PLAFOND_NICHES_EUROS;
}

/** L'impôt du barème à `parts` parts, sans décote ni réduction : l'intermédiaire
 *  du plafonnement, et la base de l'impôt estimé (`lib/estimation-impot`),
 *  affiché avec sa mention « projection non contractuelle », jamais imprimé. */
export function impotAuBareme(revenu: number, parts: number, tranches: TrancheBaremeIR[]): number {
  const quotient = revenu / parts;
  let impot = 0;
  let bas = 0;
  for (const t of tranches) {
    const haut = t.jusqu_a_euros ?? Infinity;
    if (quotient > bas) impot += (Math.min(quotient, haut) - bas) * (t.taux_pct / 100);
    bas = haut;
    if (quotient <= haut) break;
  }
  return impot * parts;
}

/** Les parts qui divisent le revenu pour le placer dans le barème : celles du
 *  foyer, ou les seules parts de base quand le plafonnement joue (CGI art.
 *  197-2). La TMI et le tableau des tranches lisent le même quotient, le
 *  plafonnement compris. */
export function partsDuQuotient(
  revenuImposable: number, parts: number, tranches: TrancheBaremeIR[],
  plafonnement: { partsDeBase: number; plafond: number } | null = null,
): number {
  const n = parts > 0 ? parts : 1;
  if (!plafonnement || n <= plafonnement.partsDeBase || revenuImposable <= 0) return n;
  const avantage = impotAuBareme(revenuImposable, plafonnement.partsDeBase, tranches)
    - impotAuBareme(revenuImposable, n, tranches);
  return avantage > plafonnement.plafond ? plafonnement.partsDeBase : n;
}

/** La tranche marginale : le quotient familial placé dans le barème. Nulle quand
 *  rien ne permet de la lire. Le quotient est PLAFONNÉ (CGI art. 197-2,
 *  `plafonnementDuQuotient`) : quand l'avantage des parts au-delà des parts de
 *  base dépasse le plafond, le dernier euro est taxé à la tranche du quotient
 *  des seules parts de base. Jumelle de `bilan_fiscalite.tmi_calculee`. */
export function tmiCalculee(
  revenuImposable: number, parts: number, tranches: TrancheBaremeIR[],
  plafonnement: { partsDeBase: number; plafond: number } | null = null,
): string | null {
  if (revenuImposable <= 0 || tranches.length === 0) return null;
  const quotient = revenuImposable / partsDuQuotient(revenuImposable, parts, tranches, plafonnement);
  const tranche = tranches.find((t) => t.jusqu_a_euros === null || quotient <= t.jusqu_a_euros);
  // Le code de la liste TMI (« 30% »), pas un pourcentage affiché.
  return tranche ? String(tranche.taux_pct) + "%" : null;
}

/** Le crédit d'impôt de la liste qui reprend la dépense « Salariés à
 *  domicile » de Charges. */
const DISPOSITIF_EMPLOI_A_DOMICILE = "Emploi à domicile";

/** Ce qui entre dans la jauge du plafonnement global, en AVANTAGE FISCAL : le
 *  crédit d'impôt des salariés vaut la moitié de la dépense, les dons sont hors
 *  plafonnement (CGI, art. 200), et un dispositif échu ne compte plus. Une
 *  ligne « Emploi à domicile » en cours remplace la dépense reprise de
 *  Charges : comptées toutes deux, le même emploi pesait deux fois dans la
 *  jauge. La saisie du CGP prime. */
export function totalNiches(
  lignes: LigneDispositif[], salariesDomicile: number,
  enNombre: (montant: string) => number, annee = new Date().getFullYear(),
): number {
  const enCours = lignes.filter((l) => !l.anneeFin || Number(l.anneeFin) >= annee);
  const repris = enCours.some((l) => l.dispositif === DISPOSITIF_EMPLOI_A_DOMICILE) ? 0 : salariesDomicile / 2;
  return enCours.reduce(
    (total, l) => total + enNombre(l.montant) * (PART_RETENUE.get(l.dispositif) ?? 1), repris,
  );
}

export type LigneDispositif = {
  dispositif: string; montant: string; anneeFin: string;
  /** La ligne proposée par un bien qu'elle confirme (`bien:<rang>:dispositif:<clé>`),
   *  ou le PER dont elle reprend les versements (`per:<rang>`). */
  remplace?: string;
  /** Le dernier montant calculé depuis le PER ; un montant différent est
   *  une saisie du CGP, qui prime (`lib/versements-per`). */
  montantCalcule?: string;
};

/** Les dispositifs de la liste hors du plafonnement global de 10 000 € : les dons
 *  (CGI, art. 200) et Malraux (CGI, art. 200-0 A, 2 b). Le calcul de l'impôt les compte,
 *  la jauge des niches non. */
const HORS_PLAFONNEMENT = new Set(["Dons", "Malraux"]);

export function sousPlafonnement(lignes: LigneDispositif[]): LigneDispositif[] {
  return lignes.filter((l) => !HORS_PLAFONNEMENT.has(l.dispositif));
}

/** Les donations réalisées. Le bloc n'est plus dans l'état civil et
 *  l'abattement restant ne se calcule pas ; les lignes d'avant restent stockées
 *  dans la fiche et le bilan imprimé les lit. */
export type Donation = {
  donateur: string; beneficiaire: string; date: string; montant: string;
  donateurRef?: string; beneficiaireRef?: string;
};
