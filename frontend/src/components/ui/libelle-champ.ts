import * as React from "react";

/**
 * LE LIBELLÉ D'UN CHAMP NOMME SON CONTRÔLE.
 *
 * Le bilan patrimonial pose son libellé à côté du champ (`Field`, dans
 * `commun/ChampsFiche`), sans `htmlFor` : à l'oeil, « Pièce d'identité » est
 * bien au-dessus de son champ ; pour un lecteur d'écran, le champ n'avait
 * aucun nom (placeholder seul, « CNI / Passeport », ou rien). Mesuré sur une
 * fiche : 33 contrôles muets sur les cinq sections du bilan.
 *
 * Le libellé publie son identifiant ici, et les contrôles du kit (`Input`,
 * `Textarea`, `SelectTrigger`) s'en servent comme `aria-labelledby` quand
 * l'appelant ne les a pas déjà nommés. Corrigé à la source : les 89 champs du
 * bilan, et ceux qui viendront, sans en reprendre un seul.
 */
export const LibelleChampContext = React.createContext<string | undefined>(undefined);

/** L'identifiant du libellé englobant, sauf si le contrôle porte déjà un nom. */
export function useLibelleChamp(props: {
  "aria-label"?: string;
  "aria-labelledby"?: string;
}): string | undefined {
  const libelleId = React.useContext(LibelleChampContext);
  if (props["aria-label"] || props["aria-labelledby"]) return undefined;
  return libelleId;
}
