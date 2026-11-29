/**
 * Retenir le conseiller qui quitte une saisie non enregistrée.
 *
 * Une saisie longue (plusieurs onglets, plusieurs minutes) se perd sinon sans
 * un mot : un F5, un retour du navigateur ou un clic dans le menu vident tout.
 *
 * **Pourquoi pas `useBlocker`** : il n'existe qu'avec un routeur de données
 * (`createBrowserRouter`), et l'application monte un `BrowserRouter`
 * (`App.tsx`). Passer l'application entière à un routeur de données pour un
 * seul écran serait hors de proportion. D'où trois prises, une par porte de
 * sortie :
 *
 * - **rechargement, fermeture d'onglet, adresse tapée** : `beforeunload`, la
 *   boîte du navigateur (son texte n'est pas le nôtre, il l'impose) ;
 * - **navigation interne** (lien, `navigate`) : le `navigator` du routeur est
 *   enveloppé le temps de la garde. Un changement de la seule chaîne de requête
 *   passe (un écran peut écrire son état dans l'URL après une création) ;
 * - **retour et avance du navigateur** : le `popstate` est intercepté avant
 *   l'écouteur du routeur, puis l'historique est ramené d'où il partait
 *   (`history.go`), grâce à l'index que l'historique du routeur range dans
 *   `history.state.idx`.
 *
 * **Devancer le routeur** : sur `window`, Chromium
 * appelle les écouteurs `popstate` dans l'ordre où ils ont été posés, la phase
 * de capture n'y change rien. Un écouteur posé par l'écran, donc après celui du
 * `BrowserRouter`, passait en second : le routeur avait déjà démonté l'éditeur.
 * D'où un écouteur unique, posé au chargement de ce module (importé par
 * `main.tsx` avant le rendu), qui passe la main à la garde armée.
 *
 * Le hook ne dessine rien : il dit qu'une sortie attend, et l'écran pose son
 * `AlertDialog` de la charte. `liberer` laisse partir une navigation voulue par
 * l'écran lui-même (un enregistrement qui ouvre sa fiche, par exemple).
 */
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { UNSAFE_NavigationContext, useLocation } from "react-router-dom";

type Sortie = () => void;

/** Une garde armée : vrai si elle a pris le `popstate` pour elle. */
type Intercepteur = (e: PopStateEvent) => boolean;
const intercepteurs: Intercepteur[] = [];

if (typeof window !== "undefined") {
  window.addEventListener(
    "popstate",
    (e) => {
      const garde = intercepteurs[intercepteurs.length - 1];
      if (garde?.(e)) e.stopImmediatePropagation();
    },
    true,
  );
}

/** Le chemin d'une destination de `navigate`, sans sa chaîne de requête. */
function cheminDe(to: unknown): string | null {
  if (typeof to === "string") {
    const fin = to.search(/[?#]/);
    return fin === -1 ? to : to.slice(0, fin);
  }
  if (to && typeof to === "object" && "pathname" in to) {
    return (to as { pathname?: string }).pathname ?? null;
  }
  return null;
}

export function useGardeSortie(actif: boolean): {
  sortieEnAttente: boolean;
  confirmerSortie: () => void;
  annulerSortie: () => void;
  liberer: () => void;
} {
  const { navigator } = useContext(UNSAFE_NavigationContext);
  const location = useLocation();
  const [sortie, setSortie] = useState<Sortie | null>(null);
  // Une navigation voulue par l'écran (après un enregistrement) : la garde la
  // laisse passer une fois, sans attendre le rendu qui la désarmerait.
  const libre = useRef(false);
  // L'index d'historique de la page courante, lu à chaque changement de lieu :
  // au `popstate`, `history.state` est déjà celui de la page d'arrivée.
  const indexCourant = useRef<number | null>(null);
  const cheminCourant = useRef(location.pathname);
  // Le `popstate` provoqué par notre propre `history.go` de retour.
  const retourEnCours = useRef(false);

  useEffect(() => {
    cheminCourant.current = location.pathname;
    const etat = window.history.state as { idx?: number } | null;
    indexCourant.current = typeof etat?.idx === "number" ? etat.idx : null;
  }, [location]);

  // Rechargement, fermeture, adresse tapée.
  useEffect(() => {
    if (!actif) return;
    const avantDeQuitter = (e: BeforeUnloadEvent) => {
      if (libre.current) return;
      e.preventDefault();
      // Exigé par Chrome pour afficher la boîte.
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", avantDeQuitter);
    return () => window.removeEventListener("beforeunload", avantDeQuitter);
  }, [actif]);

  // Liens et `navigate` internes.
  useEffect(() => {
    if (!actif) return;
    const nav = navigator as typeof navigator & {
      push: (...args: unknown[]) => void;
      replace: (...args: unknown[]) => void;
    };
    const pushOriginal = nav.push;
    const replaceOriginal = nav.replace;
    const garder = (original: (...args: unknown[]) => void) =>
      (...args: unknown[]) => {
        const chemin = cheminDe(args[0]);
        if (libre.current || chemin === null || chemin === cheminCourant.current) {
          original.apply(nav, args);
          return;
        }
        setSortie(() => () => original.apply(nav, args));
      };
    nav.push = garder(pushOriginal);
    nav.replace = garder(replaceOriginal);
    return () => {
      nav.push = pushOriginal;
      nav.replace = replaceOriginal;
    };
  }, [actif, navigator]);

  // Retour et avance du navigateur.
  useEffect(() => {
    if (!actif) return;
    const auPopstate: Intercepteur = (e) => {
      if (libre.current) return false;
      if (retourEnCours.current) {
        // Le `go` de retour : l'historique est revenu sur la page, le routeur
        // n'a rien à en savoir.
        retourEnCours.current = false;
        return true;
      }
      const etat = e.state as { idx?: number } | null;
      const depart = indexCourant.current;
      if (typeof etat?.idx !== "number" || depart === null) return false;
      const ecart = etat.idx - depart;
      if (ecart === 0) return false;
      retourEnCours.current = true;
      window.history.go(-ecart);
      setSortie(() => () => {
        libre.current = true;
        window.history.go(ecart);
      });
      return true;
    };
    intercepteurs.push(auPopstate);
    return () => {
      const rang = intercepteurs.indexOf(auPopstate);
      if (rang !== -1) intercepteurs.splice(rang, 1);
    };
  }, [actif]);

  const confirmerSortie = useCallback(() => {
    const partir = sortie;
    setSortie(null);
    libre.current = true;
    partir?.();
  }, [sortie]);

  const annulerSortie = useCallback(() => setSortie(null), []);
  const liberer = useCallback(() => {
    libre.current = true;
  }, []);

  // Une garde réarmée repart fermée : `libre` ne vaut que pour la sortie qu'il
  // a laissée passer.
  useEffect(() => {
    if (actif) libre.current = false;
  }, [actif]);

  return { sortieEnAttente: sortie !== null, confirmerSortie, annulerSortie, liberer };
}
