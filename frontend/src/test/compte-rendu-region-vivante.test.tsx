/**
 * La région vivante du compte rendu existe AVANT sa phrase. Montée en
 * même temps que son texte, elle ne serait pas annoncée par la plupart des
 * lecteurs d'écran. Le même noeud porte les deux états ;
 * vide, il n'a pas encore `role="status"`, pour que les écrans qui cherchent
 * « le » statut affiché n'en trouvent pas un fantôme.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import CompteRendu from "@/components/commun/CompteRendu";

describe("CompteRendu, région vivante", () => {
  it("vide : un noeud `aria-live` présent, sans rôle ni place", () => {
    const { container } = render(<CompteRendu valeur={null} className="mb-3" />);
    const noeud = container.querySelector("[aria-live='polite']");
    expect(noeud).not.toBeNull();
    expect(noeud!.className).toBe("sr-only");
    expect(screen.queryByRole("status")).toBeNull();
  });

  /* En tête d'une pile `space-y-*`, la région vide ferait du premier vrai
     bloc un « suivant » (`:not([hidden]) ~
     :not([hidden])`), qui gagnerait une marge haute. En tête, elle se masque ;
     plus bas, elle reste présente et ne change rien aux marges. */
  it("vide en tête de pile : masquée ; vide plus bas : présente", () => {
    const { container } = render(
      <div className="space-y-6">
        <CompteRendu valeur={null} />
        <p>Premier bloc</p>
        <CompteRendu valeur={null} />
      </div>,
    );
    const [tete, milieu] = container.querySelectorAll("[aria-live='polite']");
    expect((tete as HTMLElement).hidden).toBe(true);
    expect((milieu as HTMLElement).hidden).toBe(false);
  });

  it("la phrase s'écrit dans LE MÊME noeud", () => {
    const { container, rerender } = render(<CompteRendu valeur={null} />);
    const avant = container.querySelector("[aria-live='polite']");
    rerender(<CompteRendu valeur={{ ton: "refus", phrase: "Refusé." }} />);
    const apres = screen.getByRole("status");
    expect(apres).toBe(avant);
    expect(apres.textContent).toBe("Refusé.");
    expect(apres.className).toContain("text-destructive");
  });
});
