/**
 * Le client référent toujours en
 * premier, partout (onglets, légendes et couleurs des graphiques, colonnes des
 * tableaux). Le référent est le premier membre du foyer (`foyer.premier_membre_id`,
 * servi en tête de `membres_foyer`).
 *
 * L'ordre ne change que l'AFFICHAGE : les clés stockées (`personne1`,
 * `personne2`, `personne:<id>`) ne sont jamais réécrites.
 */

export type MembreOrdonne = { personne_id: string };

/** Les éléments dans l'ordre du foyer : ceux d'un membre dans cet ordre, puis
 *  le reste (commun, foyer, personne inconnue), à sa place relative. Sans foyer
 *  de deux membres, la liste reste telle quelle. Ne modifie pas `elements`. */
export function dansLOrdreDuFoyer<T>(
  elements: readonly T[],
  personneDe: (element: T) => string | null | undefined,
  ordre: readonly MembreOrdonne[],
): T[] {
  if (ordre.length < 2) return [...elements];
  const rang = (element: T) => {
    const personne = personneDe(element);
    const trouve = personne ? ordre.findIndex((m) => m.personne_id === personne) : -1;
    return trouve < 0 ? ordre.length : trouve;
  };
  return elements
    .map((element, index) => ({ element, index, rang: rang(element) }))
    .sort((a, b) => a.rang - b.rang || a.index - b.index)
    .map(({ element }) => element);
}

/** Les éléments CONCERNÉS dans l'ordre du foyer, sur les places qu'ils
 *  occupent ; les autres ne bougent pas (ex. : les lignes « Versements PER »
 *  parmi les autres déductions). Ne modifie pas `elements`. */
export function dansLOrdreDuFoyerSurPlace<T>(
  elements: readonly T[],
  concerne: (element: T) => boolean,
  personneDe: (element: T) => string | null | undefined,
  ordre: readonly MembreOrdonne[],
): T[] {
  const ranges = dansLOrdreDuFoyer(elements.filter(concerne), personneDe, ordre);
  let suivant = 0;
  return elements.map((element) => (concerne(element) ? ranges[suivant++] : element));
}

/** La personne derrière une clé positionnelle (`personne1`, `personne2`) d'un
 *  document : `personne1` est celle qui le porte. `null` pour toute autre clé. */
export function parPosition(
  idPersonne1: string | null | undefined, idPersonne2: string | null | undefined,
): (cle: string) => string | null {
  return (cle) => (cle === "personne1" ? idPersonne1 ?? null : cle === "personne2" ? idPersonne2 ?? null : null);
}

/** Les parts d'un graphique par personne (légende et couleurs) : dans l'ordre
 *  des personnes reçues, déjà celui du foyer, le reste (« Commun ») en dernier.
 *  Chacune garde SA couleur, quels que soient les montants et même quand une
 *  autre n'a rien. `couleurDuReste` : la couleur propre du reste, au
 *  lieu du rang suivant de la palette. */
export function dansLOrdreDesPersonnes<P extends { code: string }>(
  parts: readonly P[], personnes: readonly { cle: string }[], palette: readonly string[],
  couleurDuReste?: string,
): (P & { couleur: string })[] {
  const rangDe = (code: string) => {
    const rang = personnes.findIndex((p) => p.cle === code);
    return rang < 0 ? personnes.length : rang;
  };
  return [...parts]
    .sort((a, b) => rangDe(a.code) - rangDe(b.code))
    .map((part) => ({
      ...part,
      couleur: couleurDuReste && rangDe(part.code) === personnes.length
        ? couleurDuReste : palette[rangDe(part.code) % palette.length],
    }));
}
