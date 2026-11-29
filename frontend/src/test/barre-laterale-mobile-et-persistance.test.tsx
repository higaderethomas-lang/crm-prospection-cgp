/**
 * Deux comportements de la barre latérale.
 *
 * **Au téléphone.** Le panneau mobile (une feuille de 288 px) n'hérite pas
 * de l'état replié du bureau : sinon il s'ouvrirait sur onze icônes sans un
 * mot. Et il se ferme sur l'écran qu'on vient de choisir.
 *
 * **Au rechargement.** Le cookie `sidebar:state`, écrit à chaque bascule,
 * est relu : sinon la barre dépliée se replierait à chaque F5.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppSidebar } from "@/components/AppSidebar";
import { SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";

const moi = vi.fn();
vi.mock("@/hooks/useMoi", () => ({ useMoi: () => moi() }));
let mobile = false;
vi.mock("@/hooks/use-mobile", () => ({ useIsMobile: () => mobile }));

beforeEach(() => {
  moi.mockReturnValue({ data: { role_global: "admin_groupe" }, isPending: false });
});
afterEach(() => {
  mobile = false;
  document.cookie = "sidebar:state=; path=/; max-age=0";
});

function afficher(defaultOpen = false) {
  return render(
    <MemoryRouter initialEntries={["/mon-cabinet"]}>
      <SidebarProvider defaultOpen={defaultOpen}>
        <AppSidebar />
        <SidebarTrigger />
        <Routes>
          <Route path="*" element={null} />
        </Routes>
      </SidebarProvider>
    </MemoryRouter>,
  );
}

const bouton = () => screen.getByRole("button", { name: "Replier ou déplier la barre latérale" });

describe("le panneau mobile", () => {
  it("montre ses libellés, quel que soit l'état replié du bureau", () => {
    mobile = true;
    afficher(false);
    fireEvent.click(bouton());
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getByText("Réglages").className).not.toContain("sr-only");
    expect(screen.getByText("Mon cabinet").className).not.toContain("sr-only");
  });

  it("se referme quand on choisit une destination", () => {
    mobile = true;
    afficher(false);
    fireEvent.click(bouton());
    fireEvent.click(screen.getByText("Réglages"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("l'état de la barre au rechargement", () => {
  it("relit le cookie plutôt que de repartir repliée", () => {
    document.cookie = "sidebar:state=true; path=/";
    afficher(false);
    expect(screen.getByText("Mon cabinet").className).not.toContain("sr-only");
  });

  it("garde l'état choisi d'un montage à l'autre", () => {
    const premier = afficher(false);
    fireEvent.click(bouton());
    expect(screen.getByText("Mon cabinet").className).not.toContain("sr-only");
    premier.unmount();
    afficher(false);
    expect(screen.getByText("Mon cabinet").className).not.toContain("sr-only");
  });

  it("part de `defaultOpen` à la toute première visite", () => {
    afficher(false);
    expect(screen.getByText("Mon cabinet").className).toContain("sr-only");
  });
});
