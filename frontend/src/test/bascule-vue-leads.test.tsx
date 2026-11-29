/** Bascule de l'onglet Leads : « Tous les leads » n'est offert
 *  qu'à qui voit plus que son portefeuille. */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BasculeVueLeads } from "@/components/crm/BasculeVueLeads";

describe("BasculeVueLeads", () => {
  it("un conseiller : Mes leads et Pot commun seulement", () => {
    render(<BasculeVueLeads vue="mes_leads" onVue={() => {}} />);
    expect(screen.getByRole("button", { name: "Mes leads" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Pot commun" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tous les leads" })).toBeNull();
  });

  it("un titulaire : Tous les leads en plus", () => {
    const onVue = vi.fn();
    render(<BasculeVueLeads vue="mes_leads" onVue={onVue} avecTous />);
    fireEvent.click(screen.getByRole("button", { name: "Tous les leads" }));
    expect(onVue).toHaveBeenCalledWith("tous");
  });
});
