/**
 * Les puces Oui / Non : la valeur reste
 * un mot, une saisie libre d'avant se lit intacte, un second clic efface.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { PucesOuiNon } from "@/components/commun/PucesOuiNon";

function monter(valeur: string) {
  const surChange = vi.fn();
  render(<PucesOuiNon libelle="Pouvoirs statutaires suffisants ?" valeur={valeur} surChange={surChange} />);
  return surChange;
}

describe("PucesOuiNon", () => {
  it("écrit le mot choisi", () => {
    const surChange = monter("");
    fireEvent.click(screen.getByRole("button", { name: "Oui" }));
    expect(surChange).toHaveBeenCalledWith("Oui");
  });

  it("lit la casse d'avant et efface au second clic", () => {
    const surChange = monter("NON");
    expect(screen.getByRole("button", { name: "Non" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Non" }));
    expect(surChange).toHaveBeenCalledWith("");
  });

  it("une saisie libre d'avant reste lisible, aucune puce retenue", () => {
    monter("Oui sous réserve de l'AG");
    expect(screen.getByText("Saisi avant : « Oui sous réserve de l'AG »")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Oui" })).toHaveAttribute("aria-pressed", "false");
  });
});
