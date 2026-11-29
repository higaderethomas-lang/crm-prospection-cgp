/**
 * L'écart de revenus à la retraite. Ligne
 * indicative sous les pensions estimées : (pensions estimées de chaque personne
 * + revenus du patrimoine, qui continuent à la retraite) comparés aux revenus
 * actuels du foyer, nets avant impôt, ramenés au mois.
 *
 * Les deux côtés passent par `revenusDuFoyerCalcules` (« Revenus du foyer » de
 * Fiscalité), sur les seuls revenus RÉCURRENTS (`recurrent` de
 * `detailLigne`, la base du `netRecurrent` de la synthèse) : une plus-value, un
 * revenu exceptionnel, un rachat ou une ligne marquée non récurrente ne gonfle
 * pas la baisse et ne continue pas à la retraite. Les allocations (prestations
 * sociales) non plus : elles s'arrêtent en général avant la retraite.
 */
import {
  FONCIERS, LOCATION_MEUBLES, PRESTATIONS_SOCIALES, RCM_DIVIDENDES, RCM_INTERETS, type OrigineRevenu,
} from "@/lib/bilan-revenus";
import { montantEnNombre } from "@/lib/formats";
import { revenusDuFoyerCalcules } from "@/lib/impot-revenu";

/** Les revenus du patrimoine, qui continuent à la retraite : fonciers, meublé,
 *  revenus mobiliers (dividendes, intérêts), et les loyers remontés d'un bien
 *  (un meublé remonte en BIC). Un BIC saisi est une activité : il s'arrête. */
const CATEGORIES_DU_PATRIMOINE: ReadonlySet<string> = new Set([
  FONCIERS, LOCATION_MEUBLES, RCM_DIVIDENDES, RCM_INTERETS,
]);

export function estRevenuDuPatrimoine(ligne: { categorie?: string; origine?: OrigineRevenu }): boolean {
  return ligne.origine === "bien_locatif" || CATEGORIES_DU_PATRIMOINE.has(ligne.categorie ?? "");
}

type DetailRevenu = Parameters<typeof revenusDuFoyerCalcules>[0][number] & {
  ligne: { categorie?: string; origine?: OrigineRevenu };
  recurrent: boolean;
};

/** `null` tant qu'aucune pension n'est saisie (la ligne ne s'affiche pas).
 *  Les pensions sont STOCKÉES en €/an ; tout ce qui sort est mensuel
 *  (« revenus mensuels actuels du foyer · pensions mensuelles estimées · taux
 *  de remplacement · perte de revenus »).
 *  - `actuelsMensuels` : les revenus actuels récurrents du foyer ;
 *  - `pensionsMensuelles` : la somme des pensions saisies ;
 *  - `patrimoineMensuel` : les revenus du patrimoine, qui continuent ;
 *  - `mensuel` : les revenus du foyer à la retraite (pensions + patrimoine) ;
 *  - `tauxRemplacementPct` : `mensuel` rapporté aux revenus actuels ;
 *  - `ecartPct` : la perte (ou le gain), taux de remplacement moins 100.
 *  Les deux pourcentages sont `null` sans revenus actuels, ou tant qu'une
 *  pension manque.
 *
 *  Dans un couple dont une seule pension est saisie, le salaire de l'autre
 *  compterait aux revenus actuels et rien pour lui à la retraite (-57,9 % au
 *  lieu de -36,5 %). La ligne reste dès qu'au moins une pension est saisie,
 *  `manquantes` nomme qui n'a pas la
 *  sienne (`noms`, dans l'ordre des pensions), et le pourcentage attend que
 *  toutes le soient. */
export function revenusDuFoyerALaRetraite({ details, pensions, noms = [] }: {
  details: readonly DetailRevenu[];
  pensions: readonly string[];
  noms?: readonly string[];
}): {
  actuelsMensuels: number; pensionsMensuelles: number; patrimoineMensuel: number; mensuel: number;
  tauxRemplacementPct: number | null; ecartPct: number | null; manquantes: string[];
} | null {
  const saisies = pensions.filter((p) => p.trim() !== "");
  if (saisies.length === 0) return null;
  const manquantes = pensions
    .map((p, rang) => (p.trim() === "" ? noms[rang] ?? "" : null))
    .filter((nom): nom is string => nom !== null);
  const recurrents = details.filter((d) => d.recurrent && d.ligne.categorie !== PRESTATIONS_SOCIALES);
  const actuels = revenusDuFoyerCalcules(recurrents);
  const patrimoine = revenusDuFoyerCalcules(recurrents.filter((d) => estRevenuDuPatrimoine(d.ligne)));
  const pensionsAnnuelles = saisies.reduce((total, p) => total + montantEnNombre(p), 0);
  const aLaRetraite = pensionsAnnuelles + patrimoine;
  const taux = actuels > 0 && manquantes.length === 0 ? (aLaRetraite / actuels) * 100 : null;
  return {
    actuelsMensuels: actuels / 12,
    pensionsMensuelles: pensionsAnnuelles / 12,
    patrimoineMensuel: patrimoine / 12,
    mensuel: aLaRetraite / 12,
    tauxRemplacementPct: taux,
    ecartPct: taux === null ? null : taux - 100,
    manquantes,
  };
}
