import { useEffect, useRef } from "react";

/**
 * La valeur du rendu courant, lue par un effet qui ne doit PAS en dépendre.
 *
 * Le cas de cinq écrans : un formulaire se recopie de
 * sa source quand on CHANGE de source (autre lead, autre grille, ouverture du
 * dialogue), jamais quand la même est relue pendant la saisie (polling,
 * invalidation), sans quoi la saisie s'efface sous les doigts. L'effet de
 * recopie ne dépend donc que de l'identifiant ; la source, elle, se lit ici.
 *
 * La ref se pose dans un effet, pas pendant le rendu : les effets d'un même
 * composant s'exécutent dans l'ordre de déclaration, donc appeler ce hook
 * AVANT l'effet qui le lit suffit à ce que celui-ci voie la valeur du rendu.
 */
export function useValeurCourante<T>(valeur: T) {
  const ref = useRef(valeur);
  useEffect(() => {
    ref.current = valeur;
  });
  return ref;
}
