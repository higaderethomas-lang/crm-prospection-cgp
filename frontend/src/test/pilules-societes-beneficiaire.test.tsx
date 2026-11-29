/**
 * Depuis la fiche d'un bénéficiaire effectif, ses sociétés sont à un clic.
 *
 * La moitié « retour » de la liaison, comme les sociétés du dirigeant :
 * une bascule entre fiches liées se lit des deux côtés, sinon on ne
 * sort d'une fiche que par où l'on y est entré.
 *
 * LE MOT DE LA PILULE COMPTE : « Bénéficiaire effectif » et non le seul nom.
 * Sans lui, elle se lit comme une société DIRIGÉE, ce qui n'est pas le même
 * lien et pas la même conformité.
 *
 * Depuis `50227ef4`, le dirigeant naît bénéficiaire effectif de sa société :
 * la rangée exclut donc ce que `idsSocietesDirigees` lui signale comme déjà
 * montré par la rangée du dessus, pour ne pas répéter la même société.
 *
 * Roster fictif fermé : Bellerive Gestion, Horizon AM.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  listerSocietesBeneficiaire: vi.fn(),
}));

import { PilulesSocietesBeneficiaire } from "@/components/crm/PilulesSocietesBeneficiaire";
import { listerSocietesBeneficiaire } from "@/lib/api-base-client";

const BELLERIVE = {
  id: "soc-1", nom: "Bellerive Gestion", statut: "prospect",
  part_detenue: "45.00", est_signataire: false,
};
const HORIZON = {
  id: "soc-2", nom: "Horizon AM", statut: "client",
  part_detenue: "10.00", est_signataire: false,
};

function monter(
  lignes: unknown[], idsSocietesDirigees: string[] = [], onOuvrir = vi.fn(),
) {
  vi.mocked(listerSocietesBeneficiaire).mockResolvedValue(lignes as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <PilulesSocietesBeneficiaire
          personneId="pp-1" onOuvrir={onOuvrir}
          idsSocietesDirigees={idsSocietesDirigees}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onOuvrir;
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.clearAllMocks());

describe("Les pilules « bénéficiaire effectif »", () => {
  it("nomment la société et le lien qui l'unit", async () => {
    monter([BELLERIVE]);
    expect(await screen.findByText("Bellerive Gestion")).toBeTruthy();
    expect(screen.getByText("Bénéficiaire effectif")).toBeTruthy();
  });

  it("ouvrent la fiche de la société", async () => {
    const onOuvrir = monter([BELLERIVE]);
    fireEvent.click(await screen.findByRole("button", { name: /Bellerive Gestion/ }));
    expect(onOuvrir).toHaveBeenCalledWith("soc-1");
  });

  it("sont MUETTES quand il n'y en a aucune", async () => {
    /** Même règle que les sociétés du dirigeant : une rangée vide en tête de
     *  fiche se lit comme un chargement qui n'aboutit pas. */
    vi.mocked(listerSocietesBeneficiaire).mockResolvedValue([]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <PilulesSocietesBeneficiaire personneId="pp-1" onOuvrir={vi.fn()} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() =>
      expect(vi.mocked(listerSocietesBeneficiaire)).toHaveBeenCalled(),
    );
    expect(container.textContent).toBe("");
  });
});

describe("Le filtre des sociétés déjà dirigées", () => {
  it("retire une société dirigée et bénéficiaire, garde celle qui n'est que bénéficiaire", async () => {
    monter([BELLERIVE, HORIZON], ["soc-1"]);
    expect(await screen.findByText("Horizon AM")).toBeTruthy();
    expect(screen.queryByText("Bellerive Gestion")).toBeNull();
  });

  it("reste muet quand toutes les sociétés bénéficiaires sont aussi dirigées", async () => {
    /** Le cas courant : un dirigeant sans autre société que la sienne ne
     *  doit pas voir une rangée vide, qui se lit comme un chargement qui
     *  n'aboutit pas. */
    vi.mocked(listerSocietesBeneficiaire).mockResolvedValue([BELLERIVE] as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <PilulesSocietesBeneficiaire
            personneId="pp-1" onOuvrir={vi.fn()}
            idsSocietesDirigees={["soc-1"]}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() =>
      expect(vi.mocked(listerSocietesBeneficiaire)).toHaveBeenCalled(),
    );
    expect(container.textContent).toBe("");
  });
});
