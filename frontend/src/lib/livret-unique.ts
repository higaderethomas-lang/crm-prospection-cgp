/**
 * UN SEUL LIVRET RÉGLEMENTÉ DE CHAQUE SORTE PAR PERSONNE : un Livret A, un
 * LDDS, un LEP. Un second du même type chez la
 * même personne déclenche une alerte, jamais un refus : la saisie reste au CGP
 * (une ligne en double peut être une reprise à fusionner).
 *
 * Le détenteur se lit par l'appelant (`detenteurDe`), qui connaît la fiche :
 * `null` quand il ne désigne personne de précis (un livret ancien resté en
 * « Commun » sur un couple, un membre parti), et la ligne ne se compare pas.
 */
const LIVRETS_UNIQUES: readonly string[] = ["Livret A", "LDDS", "LEP"];

/** Le type du livret que la ligne `rang` double chez son détenteur, `null` sinon. */
export function livretEnDouble<L extends { type: string }>(
  lignes: readonly L[], rang: number, detenteurDe: (ligne: L) => string | null,
): string | null {
  const ligne = lignes[rang];
  if (!ligne || !LIVRETS_UNIQUES.includes(ligne.type)) return null;
  const detenteur = detenteurDe(ligne);
  if (detenteur === null) return null;
  const double = lignes.some((autre, i) => i !== rang && autre.type === ligne.type && detenteurDe(autre) === detenteur);
  return double ? ligne.type : null;
}
