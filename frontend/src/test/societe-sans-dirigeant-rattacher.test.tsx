/**
 * Fiche société sans dirigeant : « Comment le rattacher » (Qualification,
 * Exercices, Projets) doit changer d'onglet ET amener la carte « Le
 * dirigeant » à l'écran.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CarteDirigeant } from "@/components/societe/CarteDirigeant";
import { SansLigneAudit } from "@/components/societe/SansLigneAudit";

/** La fiche société, réduite à ses deux onglets en jeu : l'ancre choisit
 *  l'onglet. L'état de navigation se lit en `data-etat`. */
function FicheSansDirigeant() {
  const { hash, state } = useLocation();
  return (
    <div data-testid="adresse" data-etat={JSON.stringify(state ?? null)}>
      {hash === "#societe-beneficiaires"
        ? <CarteDirigeant dirigeant={undefined} provenance="" />
        : (
          <SansLigneAudit titre="Qualification" dirigeant={undefined} peutEcrire enCours={false}
            surRemettre={vi.fn()}
          />
        )}
    </div>
  );
}

describe("société sans dirigeant : « Comment le rattacher » amène la carte « Le dirigeant »", () => {
  afterEach(() => vi.restoreAllMocks());

  it("le lien change d'onglet ET fait venir la carte à l'écran", () => {
    const defiler = vi.spyOn(Element.prototype, "scrollIntoView");
    render(<MemoryRouter initialEntries={["/societes/s1#qualification"]}><FicheSansDirigeant /></MemoryRouter>);
    fireEvent.click(screen.getByRole("link", { name: "Comment le rattacher" }));
    const carte = screen.getByText("Le dirigeant").closest("#carte-dirigeant");
    expect(carte).not.toBeNull();
    expect(defiler).toHaveBeenCalledTimes(1);
    expect(defiler.mock.instances[0]).toBe(carte);
    // La demande est consommée : un rechargement de cette entrée ne la rejoue pas.
    expect(screen.getByTestId("adresse").dataset.etat).toBe("null");
  });

  it("ouverte sans le lien (menu, adresse), la carte ne défile pas", () => {
    const defiler = vi.spyOn(Element.prototype, "scrollIntoView");
    render(<MemoryRouter initialEntries={["/societes/s1#societe-beneficiaires"]}><FicheSansDirigeant /></MemoryRouter>);
    expect(screen.getByText("Le dirigeant")).toBeInTheDocument();
    expect(defiler).not.toHaveBeenCalled();
  });
});
