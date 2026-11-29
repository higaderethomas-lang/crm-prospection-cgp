/**
 * À 390 px, la barre d'onglets défile sans barre de défilement visible : un
 * onglet long s'arrêterait au bord, coupé en plein mot, sans rien qui dise qu'il
 * reste des onglets à faire glisser.
 *
 * La capsule dit donc par quel côté elle déborde (`data-debord`), et ce côté
 * s'estompe. jsdom ne mesure rien : les largeurs sont posées à la main.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

function poserLargeurs(el: HTMLElement, { client, scroll, gauche = 0 }: { client: number; scroll: number; gauche?: number }) {
  Object.defineProperty(el, "clientWidth", { configurable: true, value: client });
  Object.defineProperty(el, "scrollWidth", { configurable: true, value: scroll });
  Object.defineProperty(el, "scrollLeft", { configurable: true, writable: true, value: gauche });
}

function afficher() {
  render(
    <Tabs defaultValue="a">
      <TabsList>
        <TabsTrigger value="a">Catalogue</TabsTrigger>
        <TabsTrigger value="b">Encours clients</TabsTrigger>
        <TabsTrigger value="c">Souscriptions en cours</TabsTrigger>
      </TabsList>
    </Tabs>,
  );
  return screen.getByRole("tablist");
}

describe("la barre d'onglets dit qu'elle déborde", () => {
  it("rien quand elle tient dans sa largeur", () => {
    const barre = afficher();
    poserLargeurs(barre, { client: 400, scroll: 400 });
    fireEvent.scroll(barre);
    expect(barre.hasAttribute("data-debord")).toBe(false);
  });

  it("le bord droit, quand des onglets restent à droite", () => {
    const barre = afficher();
    poserLargeurs(barre, { client: 332, scroll: 405 });
    fireEvent.scroll(barre);
    expect(barre.getAttribute("data-debord")).toBe("droite");
    expect(barre.className).toMatch(/data-\[debord=droite\]:\[mask-image/);
  });

  it("les deux bords au milieu du défilement, le gauche au bout", () => {
    const barre = afficher();
    poserLargeurs(barre, { client: 332, scroll: 405, gauche: 30 });
    fireEvent.scroll(barre);
    expect(barre.getAttribute("data-debord")).toBe("deux");

    poserLargeurs(barre, { client: 332, scroll: 405, gauche: 73 });
    fireEvent.scroll(barre);
    expect(barre.getAttribute("data-debord")).toBe("gauche");
  });
});
