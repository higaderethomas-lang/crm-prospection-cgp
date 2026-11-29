/* Les bornes d'un champ de réglage, dites SOUS le champ quand la saisie en
   sort : `min` et `max` posés sur un champ texte ne bornent rien, seul le
   422 du serveur le dirait, après le clic. Rien tant que la saisie est dans les
   bornes ou vide : une alerte seulement sur un vrai écart. */

const enFrancais = (n: number) => String(n).replace(".", ",");

/** `texte` : la valeur normalisée au point que rend `ChampDecimal`. */
export function noteHorsBornes(
  texte: string | undefined, min?: number | null, max?: number | null,
): string | undefined {
  if (!texte) return undefined;
  const n = Number(texte);
  if (Number.isNaN(n)) return undefined;
  const sousMin = min != null && n < min;
  const surMax = max != null && n > max;
  if (!sousMin && !surMax) return undefined;
  if (min != null && max != null) return `Entre ${enFrancais(min)} et ${enFrancais(max)}.`;
  return min != null ? `Au moins ${enFrancais(min)}.` : `Au plus ${enFrancais(max as number)}.`;
}
