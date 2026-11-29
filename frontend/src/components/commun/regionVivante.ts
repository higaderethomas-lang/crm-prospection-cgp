/**
 * Une région vivante VIDE qui ne prend aucune place, même en tête de pile.
 *
 * Le défaut : la région vide est en
 * `sr-only` (position absolue), donc hors du flux, mais elle reste un ENFANT.
 * Or les piles `space-y-*` posent leur marge par
 * `> :not([hidden]) ~ :not([hidden])` : en première position, la région vide
 * faisait du vrai premier bloc un « suivant », qui recevait 16 à 24 px de
 * marge haute qu'il n'avait pas. Ailleurs dans la pile, rien ne change (le
 * bloc suivant avait déjà un précédent), et en `flex`/`grid` à `gap` un
 * enfant absolu ne compte pas.
 *
 * Le remède, dans le composant et non chez ses cent appelants : la région
 * vide qui n'a devant elle que des frères masqués porte `hidden`, ce que le
 * sélecteur des piles exclut. Seul cet emplacement-là perd la région
 * présente d'avance (son annonce redevient celle d'avant) ; partout
 * ailleurs elle reste en place.
 *
 * Posé en effet de mise en page, avant la peinture : aucun saut visible.
 */
import { useLayoutEffect, type RefObject } from "react";

export function useRegionVivanteDiscrete(ref: RefObject<HTMLElement>, vide: boolean) {
  useLayoutEffect(() => {
    const noeud = ref.current;
    if (!noeud) return;
    let precedent = noeud.previousElementSibling;
    while (precedent instanceof HTMLElement && precedent.hidden) {
      precedent = precedent.previousElementSibling;
    }
    noeud.hidden = vide && precedent === null;
  });
}
