/**
 * Mes assureurs : la liste minimale des assureurs partenaires du cabinet
 * (nom seul), lue, complétée et réduite par qui gère le cabinet.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import MesAssureurs from "@/components/administration/MesAssureurs";
import { ApiError } from "@/lib/api-core";

const lister = vi.fn();
const ajouter = vi.fn();
const retirer = vi.fn();

vi.mock("@/lib/api-conformite-cabinet", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-conformite-cabinet")>()),
  listerAssureursCabinet: (id: string) => lister(id),
  ajouterAssureurCabinet: (id: string, nom: string) => ajouter(id, nom),
  retirerAssureurCabinet: (id: string, assureurId: string) => retirer(id, assureurId),
}));

function rendre(peutEcrire = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MesAssureurs cabinetId="c1" peutEcrire={peutEcrire} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  lister.mockReset().mockResolvedValue({
    elements: [
      { id: "a1", nom: "Assurances Exemple Vie", actif: true },
      { id: "a2", nom: "Mutuelle Exemple", actif: true },
    ],
  });
  ajouter.mockReset();
  retirer.mockReset().mockResolvedValue(undefined);
});

describe("MesAssureurs", () => {
  it("liste les assureurs du cabinet", async () => {
    rendre();
    expect(await screen.findByText("Assurances Exemple Vie")).toBeInTheDocument();
    expect(screen.getByText("Mutuelle Exemple")).toBeInTheDocument();
    expect(lister).toHaveBeenCalledWith("c1");
  });

  it("sans droit d'écriture : ni ajout ni retrait", async () => {
    rendre(false);
    await screen.findByText("Mutuelle Exemple");
    expect(screen.queryByLabelText("Ajouter un assureur")).toBeNull();
    expect(screen.queryByRole("button", { name: /Retirer/ })).toBeNull();
  });

  it("ajoute un assureur par son nom, sans espaces autour", async () => {
    ajouter.mockResolvedValue({ id: "a3", nom: "Prévoyance Exemple", actif: true });
    rendre();
    await screen.findByText("Mutuelle Exemple");
    fireEvent.change(screen.getByLabelText("Ajouter un assureur"), { target: { value: "  Prévoyance Exemple " } });
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    await waitFor(() => expect(ajouter).toHaveBeenCalledWith("c1", "Prévoyance Exemple"));
    expect(await screen.findByText("Prévoyance Exemple ajouté.")).toBeInTheDocument();
  });

  it("un doublon (409 assureur_existant) se dit en clair", async () => {
    ajouter.mockRejectedValue(new ApiError(409, "assureur_existant", "Déjà présent"));
    rendre();
    await screen.findByText("Mutuelle Exemple");
    fireEvent.change(screen.getByLabelText("Ajouter un assureur"), { target: { value: "mutuelle exemple" } });
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(await screen.findByText(/déjà dans la liste|Déjà présent/)).toBeInTheDocument();
  });

  it("retire un assureur après confirmation", async () => {
    rendre();
    const ligne = (await screen.findByText("Mutuelle Exemple")).closest("li") as HTMLElement;
    fireEvent.click(within(ligne).getByRole("button", { name: "Retirer Mutuelle Exemple" }));
    fireEvent.click(await screen.findByRole("button", { name: "Retirer" }));
    await waitFor(() => expect(retirer).toHaveBeenCalledWith("c1", "a2"));
  });

  it("liste vide : un état vide", async () => {
    lister.mockResolvedValue({ elements: [] });
    rendre();
    expect(await screen.findByText("Aucun assureur pour l'instant")).toBeInTheDocument();
  });
});
