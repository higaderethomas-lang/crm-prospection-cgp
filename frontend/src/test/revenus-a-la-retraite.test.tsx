/** La ligne des revenus à la retraite d'un couple dont une seule pension est saisie. */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RevenusALaRetraite } from "@/components/crm/RevenusALaRetraite";

describe("une pension manque", () => {
  it("la ligne dit laquelle et ne montre pas de pourcentage", () => {
    render(<RevenusALaRetraite actuelsMensuels={4000} pensionsMensuelles={2000} patrimoineMensuel={0} tauxRemplacementPct={null} ecartPct={null} manquantes={["Susan"]} />);
    const ligne = screen.getByTestId("revenus-a-la-retraite").textContent ?? "";
    expect(ligne).toContain("pension de Susan à saisir");
    expect(ligne).not.toContain("%");
  });
});
