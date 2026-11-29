import "@testing-library/jest-dom";
import { configure } from "@testing-library/react";
import { createElement } from "react";
import { vi } from "vitest";

// L'orbe d'attente (`thinking-orbs`) peint un canvas 2D en boucle
// `requestAnimationFrame` : jsdom n'a pas de contexte 2D. Partout dans les
// tests, la librairie devient un `<canvas>` inerte qui garde ses attributs
// (`data-etat`, `data-taille`, `data-encre`) : les écrans affirment l'état
// choisi et le libellé, jamais le dessin.
vi.mock("thinking-orbs", () => ({
  ThinkingOrb: ({ state, size, color, ...rest }: Record<string, unknown>) =>
    createElement("canvas", {
      ...rest,
      "data-etat": state,
      "data-taille": size,
      "data-encre": color,
    }),
}));

// LE DÉLAI D'ATTENTE DE `findBy` PASSE DE 1 s À 5 s.
//
// Ce n'est pas de la complaisance : 1 seconde est une hypothèse sur la
// VITESSE DE LA MACHINE, pas une assertion sur le produit. La suite monte à
// 290 fichiers joués en parallèle ; sous cette charge, un composant qui
// attend une requête met parfois plus d'une seconde à peindre, et le test
// tombe alors qu'il passe seul. Deux l'ont fait (le lien
// « Modifier mes modèles » et une garde de fermeture de modale), sur deux
// machines différentes, en rougissant la porte de tout le monde.
//
// Un test qui tombe au hasard coûte plus cher qu'il ne protège : on cesse de
// le lire. Ce qu'il vérifie ne change pas, seul le temps qu'on lui laisse.
configure({ asyncUtilTimeout: 5000 });

// jsdom n'implémente ni l'un ni l'autre : Radix `Select` (utilisé par
// PiecesDossierSection et consorts) les appelle à l'ouverture du menu et au
// clic sur une option, sinon une exception non gérée démonte le composant
// en plein test (`scrollIntoView is not a function`).
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}
if (!Element.prototype.hasPointerCapture) {
  Element.prototype.hasPointerCapture = () => false;
}
if (!Element.prototype.releasePointerCapture) {
  Element.prototype.releasePointerCapture = () => {};
}

// jsdom n'implémente pas ResizeObserver : `cmdk` (CommandPalette)
// l'appelle au montage de la liste, sinon une exception non gérée démonte
// le composant en plein test.
const fenetre = window as unknown as { ResizeObserver?: unknown };
if (!fenetre.ResizeObserver) {
  fenetre.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

// jsdom définit `window.scrollTo` mais le laisse « Not implemented » :
// chaque montage de `RetourEnHautDePage` (donc chaque test de wizard)
// crachait une erreur de console. Bruit pur, aucun test ne tombait - no-op
// ici ; un test qui voudrait mesurer le défilement stubbera le sien.
Object.defineProperty(window, "scrollTo", { writable: true, value: () => {} });

// Même manque pour IntersectionObserver : `embla-carousel` l'appelle au
// montage (SlidesInView), et l'exception démontait tout l'arbre rendu, pas
// seulement le carousel (guide de connexion Google des Réglages).
const fenetreIO = window as unknown as { IntersectionObserver?: unknown };
if (!fenetreIO.IntersectionObserver) {
  fenetreIO.IntersectionObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  };
}

// Ce jsdom ne fournit pas localStorage (le Node hôte réserve le nom à son
// implémentation expérimentale, jamais activée ici) : shim mémoire minimal,
// utilisé par la mémoire de visite du badge « pièces reçues ».
if (!window.localStorage) {
  const memoire = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (cle: string) => memoire.get(cle) ?? null,
      setItem: (cle: string, valeur: string) => void memoire.set(cle, String(valeur)),
      removeItem: (cle: string) => void memoire.delete(cle),
      clear: () => memoire.clear(),
      key: (i: number) => [...memoire.keys()][i] ?? null,
      get length() {
        return memoire.size;
      },
    } satisfies Storage,
  });
}

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => {},
  }),
});

// jsdom n'implémente pas Blob.text() (lecture d'un fichier déposé) : shim
// via FileReader, que jsdom implémente.
if (!Blob.prototype.text) {
  Blob.prototype.text = function (this: Blob) {
    return new Promise<string>((resoudre, rejeter) => {
      const lecteur = new FileReader();
      lecteur.onload = () => resoudre(lecteur.result as string);
      lecteur.onerror = () => rejeter(lecteur.error);
      lecteur.readAsText(this);
    });
  };
}
