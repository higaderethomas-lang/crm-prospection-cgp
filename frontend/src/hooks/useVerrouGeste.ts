/**
 * Un geste, un envoi : le verrou synchrone d'un bouton qui écrit.
 *
 * `disabled={mutation.isPending}` ne bloque pas un double clic : le second
 * clic part avant le rendu qui pose `isPending` (deux imports à une milliseconde
 * d'écart, deux copies d'un modèle). Une ref, elle, est lue et posée dans le même
 * tour de boucle que le clic.
 *
 * Le verrou se rend à la réponse, succès ou refus : un refus garde la fenêtre
 * ouverte et le geste doit pouvoir se rejouer.
 */
import type { MutateOptions } from "@tanstack/react-query";
import { useMemo, useRef } from "react";

export function useVerrouGeste() {
  const tenu = useRef(false);
  return useMemo(() => {
    const rendre = () => {
      tenu.current = false;
    };
    return {
      /** Vrai si le geste peut partir ; faux tant que le précédent n'a pas
       *  répondu. */
      prendre(): boolean {
        if (tenu.current) return false;
        tenu.current = true;
        return true;
      },
      rendre,
      /** Les rappels d'une mutation, qui rendent le verrou avant de jouer.
       *  Typés sur `MutateOptions` : le rappel reçoit la réponse de la
       *  mutation. L'ancien `never[]` la typait `never`, et rien n'en était
       *  vérifié. */
      liberant<TData, TError, TVariables, TContext>(
        rappels: MutateOptions<TData, TError, TVariables, TContext>,
      ): MutateOptions<TData, TError, TVariables, TContext> {
        return {
          ...rappels,
          onSuccess: (...args) => {
            rendre();
            return rappels.onSuccess?.(...args);
          },
          onError: (...args) => {
            rendre();
            return rappels.onError?.(...args);
          },
        };
      },
    };
  }, []);
}
