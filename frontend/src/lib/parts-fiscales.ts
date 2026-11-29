/**
 * LE NOMBRE DE PARTS FISCALES.
 * Calculé depuis l'état civil et les personnes à charge, jamais saisi.
 * Un repère pour le conseiller : le quotient familial réel dépend de cas
 * qu'on ne modélise pas (ancien combattant : jamais rencontré, non géré).
 * Veuf avec enfants et handicap (une
 * demi-part par déclarant ou enfant à charge) se calculent seuls.
 */
import { montantEnNombre } from "@/lib/formats";

/** Les situations qui font deux parts : le foyer fiscal commun. */
const SITUATIONS_DEUX_PARTS = new Set(["Marié(e)", "Pacsé(e)", "Remarié(e)", "Union civile"]);

/** Le foyer fiscal commun : deux parts de base. */
export function foyerADeuxParts(situation: string): boolean {
  // Lue sans espaces autour, comme au serveur (`bilan_revenus.synthese`).
  return SITUATIONS_DEUX_PARTS.has(situationLue(situation));
}

/** La situation sans espaces autour, partout (« Pacsé(e) » avec un espace
 *  ferait sinon deux plafonds N2 et une seule part), comme au
 *  serveur (`bilan_fiscalite`, `str(...).strip()`). */
function situationLue(situation: string | undefined): string {
  return (situation ?? "").trim();
}

type EnfantParts = { aCharge: boolean; lien?: "enfant" | "autre"; gardeAlternee?: boolean; handicap?: boolean };

export function partsFiscales(
  { situation: saisie, enfants, parentIsole, declarantsHandicapes = 0 }: {
    situation: string; enfants: EnfantParts[]; parentIsole: boolean;
    /** Les déclarants dont la case « situation de handicap » est cochée : une demi-part chacun. */
    declarantsHandicapes?: number;
  },
): number {
  const situation = situationLue(saisie);
  const enCouple = SITUATIONS_DEUX_PARTS.has(situation);
  const aCharge = enfants.filter((e) => e.aCharge && (e.lien ?? "enfant") === "enfant");
  /* Veuf(ve) avec enfant à charge : deux parts de base. La majoration de
     parent isolé ne s'y ajoute pas. */
  const veufAvecEnfant = situation === "Veuf(ve)" && aCharge.length > 0;
  let parts = enCouple || veufAvecEnfant ? 2 : 1;
  /* CGI art. 194 I : les enfants à
     charge exclusive prennent les premiers rangs, l'alterné vient après. */
  const parRang = [...aCharge.filter((e) => !e.gardeAlternee), ...aCharge.filter((e) => e.gardeAlternee)];
  parRang.forEach((e, rang) => {
    const entier = rang < 2 ? 0.5 : 1;
    parts += e.gardeAlternee ? entier / 2 : entier;
  });
  /* CGI art. 194 II : la majoration de parent isolé vaut 0,25 quand les seuls
     enfants sont en résidence alternée. */
  if (parentIsole && !enCouple && !veufAvecEnfant && aCharge.length > 0) {
    parts += aCharge.some((e) => !e.gardeAlternee) ? 0.5 : 0.25;
  }
  parts += 0.5 * declarantsHandicapes;
  // Enfant invalide : une demi-part, un quart en résidence alternée (CGI art. 194 I).
  parts += aCharge.filter((e) => e.handicap).reduce((t, e) => t + (e.gardeAlternee ? 0.25 : 0.5), 0);
  return parts;
}

/** Ce que la fiche porte pour ses parts : l'état civil et la saisie de l'avis. */
export type FichePourParts = {
  situationMatrimoniale?: string; enfants?: EnfantParts[]; parentIsole?: boolean; nbPartsSaisi?: string;
  personne1?: { handicap?: boolean }; personne2?: { handicap?: boolean };
};

/** Les déclarants dont la case « situation de handicap » est cochée : une
 *  demi-part chacun, et sa réduction complémentaire au plafonnement.
 *  `conjointHandicape`, lu sur la fiche
 *  PROPRE de l'autre membre quand le conjoint a sa fiche (écran du foyer) ;
 *  absent, `personne2` de cette fiche (conjoint saisi ici). Jumelle de
 *  `bilan_fiscalite._declarants_handicapes`. */
export function declarantsHandicapesDeLaFiche(fiche: FichePourParts, conjointHandicape?: boolean): number {
  const couple = foyerADeuxParts(fiche.situationMatrimoniale ?? "");
  const conjoint = conjointHandicape ?? Boolean(fiche.personne2?.handicap);
  return (fiche.personne1?.handicap ? 1 : 0) + (couple && conjoint ? 1 : 0);
}

/** Les parts de l'état civil, « Nombre de parts (calculé) ». Jumelle de
 *  `bilan_fiscalite.parts_calculees`. */
export function partsCalculeesDeLaFiche(fiche: FichePourParts, conjointHandicape?: boolean): number {
  return partsFiscales({
    situation: fiche.situationMatrimoniale ?? "", enfants: fiche.enfants ?? [], parentIsole: Boolean(fiche.parentIsole),
    declarantsHandicapes: declarantsHandicapesDeLaFiche(fiche, conjointHandicape),
  });
}

/** Au-delà, une saisie n'est pas un nombre de parts (faute de frappe) : la
 *  borne des supports R1 (`parts_fiscales`, `routers/supports.py`). */
const PARTS_SAISIES_MAX = 50;

/** Les parts saisies depuis l'avis priment ;
 *  vides, illisibles ou hors bornes, celles de l'état civil. Le bilan imprimé
 *  les recalcule avec la même règle
 *  (`bilan_fiscalite.parts_retenues`) : le `nbParts` stocké n'y est pas lu.
 *  Pinnée par `tools/cas_reference_bilan.json` (`parts_fiscales`). */
export function partsRetenuesDeLaFiche(fiche: FichePourParts, conjointHandicape?: boolean): number {
  return partsSaisiesLisibles(fiche.nbPartsSaisi)
    ? montantEnNombre(fiche.nbPartsSaisi ?? "") : partsCalculeesDeLaFiche(fiche, conjointHandicape);
}

/** Les parts saisies priment-elles (`partsRetenuesDeLaFiche`) ? Faux quand elles
 *  sont vides, illisibles ou hors bornes : ce sont alors celles de l'état civil,
 *  proposées, qui servent (la mention « à valider » le dit). */
export function partsSaisiesLisibles(saisie: string | null | undefined): boolean {
  const saisies = montantEnNombre(saisie ?? "");
  return saisies > 0 && saisies <= PARTS_SAISIES_MAX;
}

/** Les parts de base du foyer au sens du plafonnement (CGI art. 197 I 2) et de
 *  la décote : 2 pour le couple soumis à imposition commune, 1 sinon (veuf
 *  compris). Sans situation saisie (sinon le plafonnement ne jouerait pas),
 *  elles se lisent dans les parts retenues : ce qui reste une
 *  fois retirées les parts des enfants à charge et des déclarants invalides ;
 *  2 ou plus, un couple. */
export function partsDeBaseDuFoyer(
  { situation, enfants, parts, declarantsHandicapes = 0 }: {
    situation: string; enfants: EnfantParts[]; parts: number; declarantsHandicapes?: number;
  },
): 1 | 2 {
  const lue = situationLue(situation);
  if (lue) return SITUATIONS_DEUX_PARTS.has(lue) ? 2 : 1;
  const desEnfants = partsFiscales({ situation: "", enfants, parentIsole: false }) - 1;
  return parts - desEnfants - 0.5 * declarantsHandicapes >= 2 ? 2 : 1;
}

/** Le réglage du plafonnement (`revenus.plafonnement_quotient_familial` des
 *  paramètres du bilan), en euros. */
export type ReglagePlafonnement = {
  demi_part_euros?: number; parent_isole_euros?: number;
  /** Réductions complémentaires quand le plafond joue (brochure IR 2026) :
   *  la part supplémentaire d'un veuf avec enfant, chaque demi-part d'invalidité. */
  veuf_euros?: number; invalidite_euros?: number;
};

/** Les parts de base et le plafond de l'avantage des parts au-delà (CGI art.
 *  197-2) : 1 807 € par demi-part au-delà de 2 parts (couple) ou d'1 (veuf
 *  compris), la part du premier enfant d'un parent isolé à 4 262 €, plus les
 *  réductions complémentaires du veuf et de l'invalidité (revenus 2025,
 *  paramètres du bilan). `null` quand rien ne dépasse
 *  les parts de base ou sans réglage. La TMI le lit (`tmiCalculee`) : sans lui,
 *  une famille aisée lirait 30 % quand elle est à 41 %. Jumelle de
 *  `bilan_fiscalite._plafonnement`. */
export function plafonnementDuQuotient(
  { situation, enfants, parentIsole, parts, declarantsHandicapes = 0 }: {
    situation: string; enfants: EnfantParts[]; parentIsole: boolean; parts: number;
    declarantsHandicapes?: number;
  },
  reglage: ReglagePlafonnement | undefined,
): { partsDeBase: number; plafond: number } | null {
  const demiPart = Number(reglage?.demi_part_euros);
  if (!(demiPart > 0)) return null;
  const aCharge = enfants.filter((e) => e.aCharge && (e.lien ?? "enfant") === "enfant");
  const veufAvecEnfant = situationLue(situation) === "Veuf(ve)" && aCharge.length > 0;
  /* CGI art. 197 I 2 : 2 parts de base pour le seul couple, 1 pour un veuf même
     avec enfant (ses 2 parts de l'art. 194 ne valent pas au plafond). Sans
     situation : lues dans les parts (`partsDeBaseDuFoyer`). */
  const partsDeBase = partsDeBaseDuFoyer({ situation, enfants, parts, declarantsHandicapes });
  const enCouple = partsDeBase === 2;
  if (parts <= partsDeBase) return null;
  let plafond = (parts - partsDeBase) * 2 * demiPart;
  /* Réductions complémentaires, dues quand le plafond joue : elles relèvent
     d'autant l'avantage au-delà duquel la tranche change.
     Veuf avec enfant : sa part supplémentaire. Invalidité : chaque demi-part
     d'un déclarant ou d'un enfant à charge invalide, moitié en alternance. */
  const veufEuros = Number(reglage?.veuf_euros);
  if (veufAvecEnfant && veufEuros > 0) plafond += veufEuros;
  const invaliditeEuros = Number(reglage?.invalidite_euros);
  if (invaliditeEuros > 0) {
    const demiParts = declarantsHandicapes
      + aCharge.filter((e) => e.handicap).reduce((t, e) => t + (e.gardeAlternee ? 0.5 : 1), 0);
    plafond += demiParts * invaliditeEuros;
  }
  const parentIsoleEuros = Number(reglage?.parent_isole_euros);
  if (parentIsole && !enCouple && !veufAvecEnfant && aCharge.length > 0 && parentIsoleEuros > 0) {
    const partDuPremier = aCharge.some((e) => !e.gardeAlternee) ? 1 : 0.5;
    plafond += partDuPremier * (parentIsoleEuros - 2 * demiPart);
  }
  return { partsDeBase, plafond };
}

/** « 2,5 » : la virgule française, pas de zéro de fin. */
export function formaterParts(parts: number): string {
  return String(parts).replace(".", ",");
}
