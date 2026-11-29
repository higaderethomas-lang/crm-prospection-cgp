import { afterEach, describe, expect, it, vi } from "vitest";
import { amener } from "@/lib/amener";

/** `amener` ne défile pas en douceur quand le système demande moins de
 *  mouvement. `scrollIntoView` écrit en JS ne lit pas
 *  la règle `scroll-behavior` de index.css : la garde se fait à l'appel. */
function avecMouvementReduit(reduit: boolean) {
  vi.stubGlobal("matchMedia", (requete: string) => ({
    matches: reduit && requete.includes("prefers-reduced-motion"),
    media: requete,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

describe("amener", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("saute à la cible sous mouvement réduit", () => {
    avecMouvementReduit(true);
    const element = document.createElement("div");
    element.scrollIntoView = vi.fn();
    amener(element);
    expect(element.scrollIntoView).toHaveBeenCalledWith({ block: "center", behavior: "auto" });
  });

  it("défile en douceur sinon", () => {
    avecMouvementReduit(false);
    const element = document.createElement("div");
    element.scrollIntoView = vi.fn();
    amener(element);
    expect(element.scrollIntoView).toHaveBeenCalledWith({ block: "center", behavior: "smooth" });
  });
});
