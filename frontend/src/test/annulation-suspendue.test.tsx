/**
 * L'offre d'annuler une suppression :
 * - elle s'efface seule au bout de huit secondes ;
 * - survolée ou focalisée, elle attend : un « Annuler » sous le pointeur ou
 *   le focus clavier ne se démonte pas sous la main.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";

import { BandeauAnnulation, useAnnulation } from "@/components/commun/Annulation";

function Hote({ annuler }: { annuler: () => void }) {
  const annulation = useAnnulation();
  return (
    <div>
      <button type="button" onClick={() => annulation.proposer("biens", "Bien supprimé.", annuler)}>
        Supprimer
      </button>
      <BandeauAnnulation annulation={annulation} zone="biens" />
    </div>
  );
}

afterEach(() => {
  vi.useRealTimers();
});

describe("BandeauAnnulation", () => {
  it("s'efface seule au bout de huit secondes", () => {
    vi.useFakeTimers();
    render(<Hote annuler={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    expect(screen.getByText("Bien supprimé.")).toBeTruthy();
    act(() => { vi.advanceTimersByTime(8100); });
    expect(screen.queryByText("Bien supprimé.")).toBeNull();
  });

  it("focalisée, elle attend ; relâchée, elle repart", () => {
    vi.useFakeTimers();
    render(<Hote annuler={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    const bouton = screen.getByRole("button", { name: "Annuler" });
    fireEvent.focus(bouton);
    act(() => { vi.advanceTimersByTime(20000); });
    expect(screen.getByRole("button", { name: "Annuler" })).toBeTruthy();
    fireEvent.blur(bouton);
    act(() => { vi.advanceTimersByTime(8100); });
    expect(screen.queryByText("Bien supprimé.")).toBeNull();
  });

  it("« Annuler » rend la ligne et retire l'offre", () => {
    const annuler = vi.fn();
    render(<Hote annuler={annuler} />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(annuler).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Bien supprimé.")).toBeNull();
  });
});
