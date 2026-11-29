/**
 * Réglages au pied du rail : l'entrée quitte la
 * barre du haut et vit tout en bas du SidebarFooter, visible aussi replié.
 */
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { SidebarProvider } from "@/components/ui/sidebar";
import { AppSidebar } from "@/components/AppSidebar";

// Le rail lit l'identité pour filtrer l'entrée Administration : hors sujet.
vi.mock("@/hooks/useMoi", () => ({ useMoi: () => ({ data: undefined }) }));

function afficher(deployee: boolean) {
  return render(
    <MemoryRouter>
      <SidebarProvider defaultOpen={deployee}>
        <AppSidebar />
      </SidebarProvider>
    </MemoryRouter>,
  );
}

describe("entrée Réglages du rail", () => {
  it("le rail porte Réglages en pied, lien vers /reglages", () => {
    afficher(true);
    const lien = screen.getByRole("link", { name: "Réglages" });
    expect(lien.getAttribute("href")).toBe("/reglages");
    expect(lien.closest('[data-sidebar="footer"]')).not.toBeNull();
  });

  it("replié, l'entrée reste là (icône seule, libellé sr-only)", () => {
    // Le bouton Réduire disparaît en mode replié : Réglages, lui, reste.
    afficher(false);
    const lien = screen.getByRole("link", { name: "Réglages" });
    expect(lien.closest('[data-sidebar="footer"]')).not.toBeNull();
  });
});
