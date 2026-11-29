/**
 * L'épargne mensuelle déjà en place. La capacité
 * d'épargne saisie reste un montant global, versements actuels compris ; juste
 * en dessous, une mention remontée des supports du Patrimoine personnel (leurs
 * versements programmés), calculée, jamais saisie. Le regroupement par personne
 * se fait chez l'appelant, qui sait résoudre une attribution.
 */
import { blocDuPlacement, type BlocPlacement } from "@/lib/bilan-patrimoine";
import { euros, eurosAvecCentimes } from "@/lib/formats";

export type VersementEnPlace = { libelle: string; montant: number };

type SupportAVersements = {
  type?: string; etablissement?: string; libelle?: string; bloc?: BlocPlacement;
  versementMensuel?: string; versementsReguliers?: "oui" | "non" | "";
};

/** Les supports qui portent un versement programmé (€/mois), dans l'ordre de la
 *  liste. Les placements alternatifs n'en saisissent pas (`BlocPlacements`). */
export function versementsProgrammes(
  placements: readonly SupportAVersements[], enNombre: (montant: string) => number,
): VersementEnPlace[] {
  return placements
    .filter((p) => blocDuPlacement(p) !== "alternatifs")
    .map((p) => ({
      libelle: [p.libelle || p.type, p.etablissement].map((s) => (s ?? "").trim()).filter(Boolean).join(" ") || "Support",
      montant: enNombre(p.versementMensuel ?? ""),
    }))
    .filter((v) => v.montant > 0);
}

/** « 250 €/mois déjà en place (PER Abeille 200 €, Assurance-vie 50 €) » ; un
 *  seul support, son montant ne se répète pas : « 50 €/mois déjà en place
 *  (Assurance-vie Assureur Exemple) » (ni « dont » ni deux « : » de suite après le
 *  prénom). `null` sans versement programmé (pas de mention).
 *  Arrondies une à une, trois lignes de 33,33 € feraient 99 € sous un total
 *  de 100 €, et 0,40 € se lirait « 0 € ». Un montant à centimes fait écrire toute
 *  la mention au centime : les lignes somment le total, rien de non nul ne
 *  s'affiche 0. */
export function mentionVersementsEnPlace(versements: readonly VersementEnPlace[]): string | null {
  const lue = lireVersements(versements);
  return lue && `${lue.total}/mois déjà en place (${lue.detail})`;
}

/** « dont X €/mois déjà en place » sous la case de chaque personne : la
 *  mention courte, sous la case de la capacité
 *  d'épargne de la personne, et le détail des supports pour son infobulle.
 *  Mêmes montants que `mentionVersementsEnPlace` (au centime s'il en faut un). */
export function dejaEnPlaceSousLaCase(versements: readonly VersementEnPlace[]): { texte: string; detail: string } | null {
  const lue = lireVersements(versements);
  return lue && { texte: `dont ${lue.total}/mois déjà en place`, detail: lue.detail };
}

function lireVersements(versements: readonly VersementEnPlace[]): { total: string; detail: string } | null {
  if (versements.length === 0) return null;
  const centimes = versements.map((v) => Math.round(v.montant * 100));
  const total = centimes.reduce((somme, c) => somme + c, 0);
  const format = centimes.every((c) => c % 100 === 0) ? euros : eurosAvecCentimes;
  const detail = versements.length === 1
    ? versements[0].libelle
    : versements.map((v, rang) => `${v.libelle} ${format(centimes[rang] / 100)}`).join(", ");
  return { total: format(total / 100), detail };
}
