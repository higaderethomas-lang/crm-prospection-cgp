/**
 * Badge LCB-FT du client (statut de liste, gel des avoirs).
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { BadgeLcbftClient } from "@/components/crm/ConformiteBadges";

describe("BadgeLcbftClient", () => {
  it("un niveau figé s'affiche avec sa couleur, le mot entier en infobulle", () => {
    // « Renforcée » nu : l'entête de colonne
    // dit déjà LCB-FT, le préfixe « Vigilance » vit dans le title.
    render(<BadgeLcbftClient statut="renforcee" />);
    const badge = screen.getByText("Renforcée");
    expect(badge.className).toContain("marque-badge-warning");
    expect(badge).toHaveAttribute("title", "Vigilance renforcée");
  });

  it("le gel prime et se dit en rouge", () => {
    render(<BadgeLcbftClient statut="correspondance_a_lever" />);
    const badge = screen.getByText("Gel à lever");
    expect(badge.className).toContain("marque-badge-destructive");
    expect(badge).toHaveAttribute(
      "title",
      "Correspondance au registre national des gels à lever",
    );
  });

  it("nul rend un tiret, jamais « à faire » : le contrôle ne sort que s'il est dû", () => {
    render(<BadgeLcbftClient statut={null} />);
    expect(screen.getByText("-")).toBeInTheDocument();
    expect(screen.queryByText(/faire/)).toBeNull();
  });
});
