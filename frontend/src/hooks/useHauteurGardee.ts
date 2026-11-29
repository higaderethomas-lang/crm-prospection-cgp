/**
 * Passer d'un onglet de personne à l'autre
 * (Monsieur / Madame) faisait sauter la page.
 *
 * Cause : Radix démonte le contenu de l'onglet quitté et monte celui de
 * l'onglet choisi. Les deux formulaires n'ont pas la même hauteur (celui du
 * porteur porte l'adresse du domicile ; un membre dont la ligne n'est pas
 * encore lue ne rend rien, `EtatCivilMembre` renvoie `null`) : la page
 * raccourcit, le cadre qui défile (`main` de l'AppLayout) ramène sa position
 * dans la nouvelle hauteur, et l'écran saute vers le haut dès qu'on lisait
 * le bas de l'onglet.
 *
 * Remède : au moment de basculer, la hauteur atteinte devient le plancher
 * (`min-height`) du bloc des onglets. La page ne raccourcit plus pendant
 * qu'on alterne, la position de défilement reste. Limite connue : le plancher ne
 * fait que monter (un vide peut rester sous l'onglet le plus court) ; il
 * disparaît avec le bloc (changement d'étiquette, de fiche ou de foyer).
 */
import { useCallback, useRef } from "react";

export function useHauteurGardee<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  const garder = useCallback(() => {
    const element = ref.current;
    if (!element) return;
    const hauteur = element.getBoundingClientRect().height;
    const plancher = parseFloat(element.style.minHeight) || 0;
    if (hauteur > plancher) element.style.minHeight = `${Math.ceil(hauteur)}px`;
  }, []);
  return [ref, garder] as const;
}
