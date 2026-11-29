/**
 * LE PLAFOND D'ÉPARGNE RETRAITE PAR ANNÉE :
 * le cumul et le détail des quatre dernières années (2026, 2025, 2024, 2023).
 * Le plus ancien, perdu s'il n'est pas utilisé avant le 31 décembre, se
 * signale. Saisie manuelle en attendant l'extraction de plusieurs avis.
 */
export type PlafondsParAnnee = Record<string, string>;

const NOMBRE_ANNEES = 4;

/** Les années affichées, la plus récente d'abord. */
export function anneesAffichees(aujourdhui: Date = new Date()): string[] {
  const courante = aujourdhui.getFullYear();
  return Array.from({ length: NOMBRE_ANNEES }, (_, i) => String(courante - i));
}

export function plafondDeLAnnee(plafonds: PlafondsParAnnee | undefined, annee: string, enNombre: (m: string) => number): number {
  return enNombre(plafonds?.[annee] ?? "");
}

export function cumulPlafonds(plafonds: PlafondsParAnnee | undefined, enNombre: (m: string) => number, aujourdhui?: Date): number {
  return anneesAffichees(aujourdhui).reduce((t, a) => t + plafondDeLAnnee(plafonds, a, enNombre), 0);
}

/** L'année qui expire : la plus ancienne des quatre, si elle porte un montant. */
export function anneeQuiExpire(plafonds: PlafondsParAnnee | undefined, enNombre: (m: string) => number, aujourdhui?: Date): string | null {
  const annees = anneesAffichees(aujourdhui);
  const plusAncienne = annees[annees.length - 1];
  return plafondDeLAnnee(plafonds, plusAncienne, enNombre) > 0 ? plusAncienne : null;
}
