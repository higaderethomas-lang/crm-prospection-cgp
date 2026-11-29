/**
 * Le conseiller du lot est OBLIGATOIRE à l'import. Un lot entier sans
 * conseiller (personnes invisibles de tous les briefings) ne doit pas
 * pouvoir se reproduire : plus d'option « Non assigné », bouton bloqué
 * tant que rien n'est choisi.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import * as api from "@/lib/api";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";

type Conseillers = Parameters<typeof ImportLeadsModal>[0]["conseillers"];

function renderModale(
  onImport = vi.fn(),
  conseillers: Conseillers = [
    { id: "c1", nom: "Martin", prenom: "Tristan", cabinet_ids: [] },
    { id: "c2", nom: "Fabre", prenom: "Julien", cabinet_ids: [] },
  ],
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ImportLeadsModal
        open
        onClose={() => {}}
        onImport={onImport}
        conseillers={conseillers}
        cabinets={[]}
      />
    </QueryClientProvider>,
  );
  return onImport;
}

function passerEnPrevisualisation() {
  fireEvent.change(screen.getByRole("textbox"), {
    target: {
      value: "Nom;Prénom;Téléphone\nGarnier;Bastien;06 10 20 30 40",
    },
  });
  fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
}

beforeEach(() => {
  vi.restoreAllMocks();
  // L'aperçu vérifie les doublons du lot.
  vi.spyOn(api, "verifierDoublons").mockResolvedValue({ doublons: [] });
});

describe("conseiller obligatoire à l'import", () => {
  it("plus d'option « Non assigné », et un rappel tant que rien n'est choisi", () => {
    renderModale();
    expect(screen.queryByText("- Non assigné -")).not.toBeInTheDocument();
    expect(
      screen.getByText("Obligatoire"),
    ).toBeInTheDocument();
  });

  it("le bouton Confirmer reste bloqué sans conseiller, s'ouvre avec", async () => {
    const onImport = renderModale();
    passerEnPrevisualisation();

    const confirmer = await screen.findByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(api.verifierDoublons).toHaveBeenCalled());
    expect(confirmer).toBeDisabled();
    fireEvent.click(confirmer);
    expect(onImport).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Retour/ }));
    // Plus de placeholder ; le menu se vise par son libellé.
    fireEvent.click(screen.getByRole("combobox", { name: "Conseiller (tout le lot)" }));
    fireEvent.click(await screen.findByRole("option", { name: "Tristan MARTIN" }));
    fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));

    const confirmerActif = screen.getByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(confirmerActif).toBeEnabled());
    fireEvent.click(confirmerActif);
    await waitFor(() =>
      expect(onImport).toHaveBeenCalledWith(
        // Collé : « Autre ».
        "autre",
        expect.anything(),
        "c1",
        undefined,
      ),
    );
  });

  it("une seule option : elle est prise, l'aperçu importe sans retour", async () => {
    /** Claire, bornée à son portefeuille, ne se voit offrir qu'elle-même :
     *  l'aperçu la renvoyait choisir à l'étape d'avant. */
    const onImport = renderModale(vi.fn(), [
      { id: "c1", nom: "Morel", prenom: "Claire", cabinet_ids: [] },
    ]);
    expect(screen.queryByText("Obligatoire")).not.toBeInTheDocument();
    passerEnPrevisualisation();
    expect(screen.queryByText(/Conseiller requis/)).not.toBeInTheDocument();
    const confirmer = await screen.findByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(confirmer).toBeEnabled());
    fireEvent.click(confirmer);
    await waitFor(() =>
      expect(onImport).toHaveBeenCalledWith("autre", expect.anything(), "c1", undefined),
    );
  });
});
