/**
 * L'étiquette Objectifs prépare le R1. Elle ne
 * calcule plus de montant à réorienter ; elle montre où est le patrimoine
 * financier et la part que représente l'enveloppe que le client choisit de
 * confier. Plus de montant mobilisable (la précaution
 * se dit telle quelle, le CGP fait la soustraction).
 *
 * Rien n'est recalculé ici : les classes d'actifs viennent de
 * `repartitionPatrimoine` (`lib/bilan-patrimoine.ts`), la même lecture que la
 * synthèse du patrimoine. Écran seulement : le bilan imprimé n'a pas
 * l'anneau, il imprime le montant confié (`moyens_investissement`).
 */
import type { PartPatrimoine } from "@/lib/bilan-patrimoine";

/** Les parts de l'anneau : disponibilités bancaires · supports financiers ·
 *  épargne retraite · placements alternatifs. UNE définition du
 *  patrimoine financier (`patrimoineFinancier`) :
 *  tout le patrimoine hors immobilier, placements alternatifs compris (les
 *  titres de sociétés restent au patrimoine professionnel). Les parts somment
 *  `patrimoineFinancier`, moins un découvert (`decouvertFinancier`), qui ne se
 *  dessine pas mais se dit dans la légende. */
const PARTS_FINANCIERES: { code: string; nom: string; classes: string[] }[] = [
  { code: "comptes", nom: "Disponibilités bancaires", classes: ["comptes"] },
  /* Le nom du bloc de l'étiquette Patrimoine,
     pas « Supports financiers investis » : une même somme, un seul nom. */
  { code: "investie", nom: "Supports financiers", classes: ["investie"] },
  { code: "retraite", nom: "Épargne retraite", classes: ["retraite"] },
  { code: "alternatifs", nom: "Placements alternatifs", classes: ["alternatifs"] },
];

/** La répartition du patrimoine financier, depuis celle du patrimoine
 *  (`repartitionPatrimoine`, classes vides déjà tombées) : l'immobilier sort,
 *  le reste se regroupe en quatre parts. Une part vide tombe aussi. */
export function repartitionFinanciere(parts: readonly PartPatrimoine[]): PartPatrimoine[] {
  return PARTS_FINANCIERES
    .map(({ code, nom, classes }) => ({
      code, nom,
      valeur: parts.filter((p) => classes.includes(p.code)).reduce((total, p) => total + p.valeur, 0),
    }))
    .filter((part) => part.valeur > 0);
}

/** Ce que l'anneau dessine en trop sur LE patrimoine financier : un compte à
 *  découvert, déduit du total mais sans part à dessiner. Zéro sinon. */
export function decouvertFinancier(parts: readonly PartPatrimoine[], patrimoineFinancier: number): number {
  return Math.max(parts.reduce((total, part) => total + part.valeur, 0) - patrimoineFinancier, 0);
}

/** « soit X % du patrimoine financier » : la part, arrondie à l'entier, de
 *  l'enveloppe confiée. Null sans montant ou sans patrimoine financier. Elle
 *  peut dépasser 100 % (de l'argent venu d'ailleurs) : c'est indicatif. */
export function partDuPatrimoineFinancier(montant: number, patrimoineFinancier: number): number | null {
  if (!(montant > 0) || !(patrimoineFinancier > 0)) return null;
  return Math.round((montant / patrimoineFinancier) * 100);
}
