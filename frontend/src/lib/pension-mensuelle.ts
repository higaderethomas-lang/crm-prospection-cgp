/**
 * La pension de retraite estimée (Info Retraite) se saisit et se lit en
 * €/mois. Elle reste STOCKÉE en €/an (`pensionRetraiteEstimee`, aucune réécriture de
 * la base) ; la case divise par 12 à l'affichage et multiplie par 12 à
 * l'enregistrement. Le constat du R1, le bilan retraite et le bilan imprimé
 * lisent toujours l'annuel.
 */
import { estRenseigne } from "@/lib/bilan-revenus";
import { montantEnNombre } from "@/lib/formats";

const auCentime = (valeur: number) => String(Math.round(valeur * 100) / 100);

/** Le mensuel à afficher d'une pension stockée en €/an ; vide reste vide. */
export function mensuelDepuisAnnuel(annuel: string | null | undefined): string {
  return estRenseigne(annuel) ? auCentime(montantEnNombre(annuel) / 12) : "";
}

/** L'annuel à stocker d'une pension saisie en €/mois ; vide reste vide. */
export function annuelDepuisMensuel(mensuel: string | null | undefined): string {
  return estRenseigne(mensuel) ? auCentime(montantEnNombre(mensuel) * 12) : "";
}

/** Le mensuel qu'affiche la case, à l'euro
 *  comme tout montant du bilan (« 1 667 », jamais « 1 666.67 »). La saisie
 *  reste telle que tapée et l'annuel stocké ne change que si on la modifie. */
export function mensuelAffiche(annuel: string | null | undefined): string {
  return estRenseigne(annuel) ? String(Math.round(montantEnNombre(annuel) / 12)) : "";
}
