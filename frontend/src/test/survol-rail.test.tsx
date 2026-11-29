/**
 * Au survol d'une entrée du rail, pas de carré
 * de couleur derrière l'icône. L'effet porte sur l'icône seule (opacité et
 * léger zoom), en transition de 150 à 200 ms à l'entrée comme à la sortie, et
 * pour qui réduit les animations, le zoom part et le fondu reste.
 *
 * Ce que ces tests tiennent, rail déployé et replié : aucune classe de fond
 * au survol ni à l'appui sur les entrées (le « e » du cabinet compris) ;
 * chaque entrée porte l'effet d'icône, sa durée et sa coupure.
 */
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { SidebarProvider } from "@/components/ui/sidebar";
import { AppSidebar } from "@/components/AppSidebar";

vi.mock("@/hooks/useMoi", () => ({ useMoi: () => ({ data: undefined }) }));

function afficher(deployee: boolean) {
  return render(
    <MemoryRouter initialEntries={["/crm"]}>
      <SidebarProvider defaultOpen={deployee}>
        <AppSidebar />
      </SidebarProvider>
    </MemoryRouter>,
  );
}

/** Un fond posé au survol ou à l'appui, quel que soit le préfixe d'état
 *  (`data-[state=open]:hover:bg-...` compris). */
const FOND_AU_SURVOL = /(^|:)(hover|active):(bg-|shadow-)/;

function classes(el: Element): string[] {
  return (el.getAttribute("class") ?? "").split(/\s+/).filter(Boolean);
}

for (const deployee of [true, false]) {
  describe(`rail ${deployee ? "déployé" : "replié"}`, () => {
    it("aucune entrée ne pose de fond au survol ni à l'appui", () => {
      const { container } = afficher(deployee);
      const rail = container.querySelector('[data-sidebar="sidebar"]') as HTMLElement;
      const entrees = [
        ...rail.querySelectorAll('[data-sidebar="menu-button"]'),
        rail.querySelector('[data-sidebar="header"] a') as Element,
        // « Réduire », au pied du rail déployé.
        ...[...rail.querySelectorAll('[data-sidebar="footer"] > button')],
      ];
      expect(entrees.length).toBeGreaterThanOrEqual(3);
      for (const entree of entrees) {
        const fautives = classes(entree).filter((c) => FOND_AU_SURVOL.test(c));
        expect(fautives, entree.textContent ?? "").toEqual([]);
      }
    });

    it("l'icône de chaque entrée s'éclaire et grossit au survol, en 150 à 200 ms, sauf mouvement réduit", () => {
      const { container } = afficher(deployee);
      const boutons = container.querySelectorAll('[data-sidebar="menu-button"]');
      expect(boutons.length).toBeGreaterThanOrEqual(3);
      for (const bouton of boutons) {
        const c = classes(bouton);
        const nom = bouton.textContent ?? "";
        expect(c, nom).toContain("[&>svg]:group-hover/menu-item:scale-110");
        expect(c, nom).toContain("[&>svg]:group-hover/menu-item:opacity-100");
        expect(c.some((x) => /^\[&>svg\]:duration-(150|200)$/.test(x)), nom).toBe(true);
      }
    });

    it("mouvement réduit : l'échelle est neutralisée, la transition ne porte que sur l'opacité", () => {
      const { container } = afficher(deployee);
      const boutons = container.querySelectorAll('[data-sidebar="menu-button"]');
      for (const bouton of boutons) {
        const c = classes(bouton);
        const nom = bouton.textContent ?? "";
        // Le fondu reste (même durée, rien ne la réécrit sous mouvement réduit).
        expect(c, nom).toContain("motion-reduce:[&>svg]:[transition-property:opacity]");
        expect(c, nom).not.toContain("motion-reduce:[&>svg]:transition-none");
        expect(c.some((x) => /^motion-reduce:.*duration-/.test(x)), nom).toBe(false);
        // Ni zoom au survol ni changement à l'appui.
        expect(c, nom).toContain("motion-reduce:[&>svg]:group-hover/menu-item:scale-100");
        expect(c, nom).toContain("[&>svg]:group-active/menu-item:scale-100");
      }
      // Le « e » du cabinet suit la même règle.
      const e = container.querySelector('[data-sidebar="header"] a img') as Element;
      const ce = classes(e);
      expect(ce).toContain("motion-reduce:[transition-property:opacity]");
      expect(ce).not.toContain("motion-reduce:transition-none");
      expect(ce).toContain("motion-reduce:group-hover/logo:scale-100");
    });
  });
}

describe("« Réduire » au pied du rail déployé", () => {
  it("l'icône rétrécit légèrement à l'appui (transform seul, 150 ms), sauf mouvement réduit", () => {
    const { container } = afficher(true);
    const bouton = container.querySelector('[data-sidebar="footer"] > button') as Element;
    expect(bouton.textContent).toBe("Réduire");
    expect(classes(bouton)).toContain("group/reduire");
    const icone = classes(bouton.querySelector("svg") as Element);
    expect(icone).toContain("transition-transform");
    expect(icone).toContain("duration-150");
    expect(icone).toContain("ease-out");
    expect(icone).toContain("group-active/reduire:scale-90");
    expect(icone).toContain("motion-reduce:group-active/reduire:scale-100");
  });
});
