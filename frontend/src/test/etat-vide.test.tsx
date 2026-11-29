import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Gem } from "lucide-react";
import { EtatVide } from "@/components/commun/EtatVide";

describe("EtatVide", () => {
  it("montre la phrase, une icône décorative à la taille commune, et pas de geste par défaut", () => {
    const { container } = render(<EtatVide icone={Gem} texte="Aucun produit structuré trouvé." />);
    expect(screen.getByText("Aucun produit structuré trouvé.")).toBeInTheDocument();
    const icone = container.querySelector("svg");
    expect(icone?.getAttribute("aria-hidden")).toBe("true");
    expect(icone?.getAttribute("class")).toContain("h-10 w-10 text-muted-foreground/40");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("rend le geste sous la phrase quand il est fourni", () => {
    render(<EtatVide icone={Gem} texte="Introuvable." action={<button type="button">Retour</button>} />);
    expect(screen.getByRole("button", { name: "Retour" })).toBeInTheDocument();
  });
});
