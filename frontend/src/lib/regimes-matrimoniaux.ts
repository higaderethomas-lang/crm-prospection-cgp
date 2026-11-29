/* Les régimes matrimoniaux proposés à la saisie : liste FERMÉE de six.
   Communauté réduite aux acquêts, communauté universelle, séparation de
   biens et participation aux acquêts, plus les deux régimes du PACS
   (séparation des patrimoines, indivision). Les autres régimes ne sont plus
   proposés à la saisie. Un régime déjà porté par une fiche reste affiché :
   `regimesProposes` y ajoute la valeur courante.

   LE LIBELLÉ EST LE NOM DU RÉGIME, ET RIEN D'AUTRE : il part imprimé au bilan
   patrimonial. Ce qui aide à CHOISIR vit dans `aide`, qui reste à l'écran.
   Les libellés sont gardés à l'octet : ils sont en base. */

export interface RegimeMatrimonial {
  libelle: string;
  aide: string;
  union: "mariage" | "pacs";
}

export const REGIMES_MATRIMONIAUX: readonly RegimeMatrimonial[] = [
  { libelle: "Communauté réduite aux acquêts", aide: "régime légal, à défaut de contrat", union: "mariage" },
  { libelle: "Communauté universelle", aide: "par contrat de mariage", union: "mariage" },
  { libelle: "Séparation de biens", aide: "par contrat de mariage", union: "mariage" },
  { libelle: "Participation aux acquêts", aide: "par contrat de mariage", union: "mariage" },
  { libelle: "PACS - séparation des patrimoines", aide: "régime par défaut du PACS", union: "pacs" },
  { libelle: "PACS - indivision", aide: "sur option", union: "pacs" },
];

/** Les régimes que la situation autorise : un couple marié n'est pas sous un
 *  régime du PACS, et réciproquement. Une autre situation (union libre,
 *  divorce en cours, vide) garde toute la liste. La valeur déjà saisie reste
 *  toujours proposée : un Select ne montre jamais vide ce que la base porte. */
export function regimesProposes(situation: string, valeurCourante: string): RegimeMatrimonial[] {
  const union =
    situation === "Pacsé(e)" ? "pacs"
    : situation === "Marié(e)" || situation === "Remarié(e)" ? "mariage"
    : null;
  const liste = REGIMES_MATRIMONIAUX.filter((r) => union === null || r.union === union);
  if (valeurCourante && !liste.some((r) => r.libelle === valeurCourante)) {
    const connu = REGIMES_MATRIMONIAUX.find((r) => r.libelle === valeurCourante);
    return [...liste, connu ?? { libelle: valeurCourante, aide: "", union: "mariage" }];
  }
  return liste;
}

/** Une ligne sous le champ quand le régime enregistré contredit la situation
 *  (un régime du mariage sur une fiche pacsée, ou l'inverse) : la valeur reste,
 *  on prévient sans rien vider. Rien sinon. */
export function noteRegime(situation: string, valeur: string): string | undefined {
  const regime = REGIMES_MATRIMONIAUX.find((r) => r.libelle === valeur);
  if (!regime) return undefined;
  if (situation === "Pacsé(e)" && regime.union === "mariage") return "Régime du mariage, la fiche dit Pacsé(e).";
  if ((situation === "Marié(e)" || situation === "Remarié(e)") && regime.union === "pacs") {
    return `Régime du PACS, la fiche dit ${situation}.`;
  }
  return undefined;
}
