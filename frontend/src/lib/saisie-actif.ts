/**
 * CE QUE LA FENÊTRE D'UN ACTIF PERDRAIT À LA FERMETURE. Échap et la croix ne
 * retirent jamais une saisie : une ligne neuve saisie au-delà de son type, ou une
 * ligne existante modifiée depuis son ouverture, reste ouverte tant qu'elle est
 * incomplète ; « Annuler » est le seul geste qui la retire (neuve) ou la rend
 * telle qu'à l'ouverture (existante).
 */

/** Une valeur non saisie : chaîne vide, absente, liste vide. */
const vide = (valeur: unknown) => valeur === "" || valeur == null || (Array.isArray(valeur) && valeur.length === 0);

/** La saisie seule : clés vides retirées, clés triées (une clé vidée et une clé absente se valent). */
function saisie(valeur: unknown): unknown {
  if (Array.isArray(valeur)) return valeur.map(saisie);
  if (valeur && typeof valeur === "object") {
    return Object.fromEntries(Object.entries(valeur)
      .filter(([, v]) => !vide(v))
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([cle, v]) => [cle, saisie(v)]));
  }
  return valeur;
}

/** Vrai si les deux lignes portent la même saisie. */
export function memeSaisie(a: unknown, b: unknown): boolean {
  return JSON.stringify(saisie(a)) === JSON.stringify(saisie(b));
}

/** Vrai si rien n'est saisi hors des clés `ignorees` (posées à l'ajout, ou le type). */
export function rienDeSaisi(ligne: object, ignorees: readonly string[]): boolean {
  return Object.entries(ligne).every(([cle, valeur]) => ignorees.includes(cle) || vide(valeur));
}
