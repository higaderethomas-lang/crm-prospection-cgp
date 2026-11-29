import { cleanup, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DetailBien } from "@/components/crm/DetailBien";

const monter = (type: string, regimeLocatif?: "" | "fonciers" | "bic") => {
  const surMaj = vi.fn();
  render(<DetailBien bien={{ type, regimeLocatif, loyerAnnuel: "12000" } as never} surMaj={surMaj} surDetenteurs={() => {}} />);
  return surMaj;
};

describe("une SCPI est toujours en revenus fonciers", () => {
  it("n'offre aucun choix de régime et ramène un ancien « BIC » à « fonciers »", () => {
    const surMaj = monter("SCPI", "bic");
    expect(screen.queryByLabelText("Mode de location")).toBeNull();
    expect(surMaj).toHaveBeenCalledWith("regimeLocatif", "fonciers");
  });

  it("n'écrit rien à l'affichage quand le régime n'est pas « BIC » (le calcul lit « fonciers » par défaut)", () => {
    expect(monter("SCPI", "")).not.toHaveBeenCalled();
    cleanup();
    const surMaj = monter("SCPI", "fonciers");
    expect(surMaj).not.toHaveBeenCalledWith("regimeLocatif", expect.anything());
  });

  it("garde le choix du régime pour un investissement locatif", () => {
    const surMaj = monter("Investissement locatif", "");
    expect(screen.getByLabelText("Mode de location")).toBeInTheDocument();
    expect(surMaj).not.toHaveBeenCalled();
  });
});
