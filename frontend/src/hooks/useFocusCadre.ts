/**
 * LE CADRE QUI DÉFILE A LE FOCUS DÈS L'ARRIVÉE SUR UN ÉCRAN.
 *
 * La fenêtre ne défile pas : seul le `main` de
 * l'AppLayout défile (`h-svh`). Espace, PageDown et les flèches défilent
 * l'élément qui a le focus ou son ancêtre défilant ; une fiche fraîchement
 * chargée laisserait le focus sur `body`, hors du cadre, et ces touches ne
 * feraient rien tant qu'on n'a pas cliqué dans la page.
 *
 * Le cadre (`tabIndex={-1}`, hors de l'ordre de tabulation) prend donc le
 * focus, sans défiler (`preventScroll`), à chaque navigation. Il ne le prend
 * JAMAIS à un champ ni à une fenêtre ouverte : on ne déplace pas le curseur
 * de quelqu'un qui écrit.
 * - Changement de page (`pathname`) : le focus resté sur un lien ou un bouton
 *   (le rail, la loupe dont la palette vient de se fermer) part au cadre :
 *   Espace y relancerait le geste au lieu de défiler.
 * - Même page (section, filtre) : le cadre reprend le focus PERDU (`body`,
 *   élément démonté) ou resté hors de lui (rail, en-tête). L'entrée de menu
 *   qu'on vient de cliquer DANS le cadre garde le sien : la navigation au
 *   clavier dans le menu continue.
 *
 * QUAND : une image, puis un tour de minuteur. Une fenêtre Radix qui se ferme
 * sur la navigation rend son focus au déclencheur dans un `setTimeout(0)`
 * posé au démontage (`useRetourAuDeclencheur`) ; le nôtre, posé après, passe
 * toujours derrière et trouve le focus déjà rendu.
 */
import { useEffect, useRef, type RefObject } from "react";
import { useLocation } from "react-router-dom";

const CHAMP =
  'input, textarea, select, [role="textbox"], [role="combobox"], [role="spinbutton"], [role="slider"]';
const FENETRE =
  '[role="dialog"], [role="alertdialog"], [aria-modal="true"], [role="menu"], [role="listbox"]';

/** Le cadre peut-il prendre le focus tenu par `actif` ? */
function cadrePeutPrendreLeFocus(
  actif: Element | null,
  cadre: HTMLElement,
  changementDePage: boolean,
): boolean {
  if (!actif || actif === document.body || !actif.isConnected) return true;
  if (actif.closest(FENETRE) || actif.matches(CHAMP)) return false;
  if (actif instanceof HTMLElement && actif.isContentEditable) return false;
  return changementDePage || !cadre.contains(actif);
}

function useFocusCadre(cadre: RefObject<HTMLElement>) {
  const { pathname, key } = useLocation();
  const pagePrecedente = useRef<string | null>(null);

  useEffect(() => {
    let minuteur: ReturnType<typeof setTimeout> | undefined;
    const image = requestAnimationFrame(() => {
      minuteur = setTimeout(() => {
        /* La page vue se note ICI et non à l'entrée de l'effet : un effet
           annulé (navigation suivante avant l'image) ne compte pas comme vu. */
        const changementDePage = pagePrecedente.current !== pathname;
        pagePrecedente.current = pathname;
        const el = cadre.current;
        if (el && cadrePeutPrendreLeFocus(document.activeElement, el, changementDePage)) {
          el.focus({ preventScroll: true });
        }
      }, 0);
    });
    return () => {
      cancelAnimationFrame(image);
      clearTimeout(minuteur);
    };
  }, [cadre, pathname, key]);
}

/** Le hook dans un composant qui ne rend rien : l'AppLayout ne se recalcule
 *  pas à chaque changement d'adresse (rail, palette, cloche). */
export function FocusCadre({ cadre }: { cadre: RefObject<HTMLElement> }) {
  useFocusCadre(cadre);
  return null;
}
