/**
 * Chaque changement de page repart du haut.
 *
 * Le navigateur conserve la position de défilement d'une navigation à l'autre :
 * en cliquant depuis le bas d'une liste, on arriverait au milieu de
 * l'écran suivant, sur un contenu qui n'a rien à voir.
 *
 * Sur le seul `pathname` : un changement de paramètre de recherche (filtre,
 * page d'une liste) n'est pas une nouvelle page et ne doit pas ramener en
 * haut au milieu d'une lecture.
 */
import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/**
 * Remonter la page, sans animation.
 *
 * Exporté pour les écrans qui changent de contenu **sans changer de route** :
 * les étapes d'un wizard sont des pages pour celui qui les remplit, et
 * passer d'une étape à l'autre depuis le bas d'une longue page laisserait
 * le lecteur au milieu de l'écran suivant.
 */
function remonterEnHaut() {
  window.scrollTo({ top: 0, left: 0, behavior: "instant" as ScrollBehavior });
  /* Dans l'application, c'est le `main` de l'AppLayout qui défile, et lui
     seul : la fenêtre ne bouge pas. Les pages hors coque
     (dépôt, connexion) défilent encore par la fenêtre, d'où les deux. */
  document.querySelector("main")?.scrollTo?.({ top: 0, left: 0, behavior: "instant" as ScrollBehavior });
}

export default function RetourEnHautDePage() {
  const { pathname } = useLocation();

  useEffect(remonterEnHaut, [pathname]);

  return null;
}
