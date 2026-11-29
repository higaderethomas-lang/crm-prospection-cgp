/**
 * Feature D : palette de recherche globale (Cmd+K). La
 * sélection navigue vers la fiche (prospect, client) ou vers l'onglet CRM
 * adapté (lead : pas de fiche routée, retour à l'onglet Leads).
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const naviguer = vi.fn();
vi.mock("react-router-dom", async (importOriginal) => ({
  ...(await importOriginal<typeof import("react-router-dom")>()),
  useNavigate: () => naviguer,
}));

const rechercher = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, rechercherCrm: (q: string) => rechercher(q) };
});

import { CommandPalette } from "@/components/CommandPalette";

function afficher(open = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onOpenChange = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <CommandPalette open={open} onOpenChange={onOpenChange} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onOpenChange;
}

beforeEach(() => {
  naviguer.mockReset();
  rechercher.mockReset();
});

describe("CommandPalette", () => {
  it("navigue vers la fiche d'un prospect sélectionné", async () => {
    rechercher.mockResolvedValue({
      elements: [{ id: "p1", nom: "Chevalier", prenom: "Anne", statut: "prospect" }],
    });
    const onOpenChange = afficher();
    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), { target: { value: "cheval" } });

    const item = await screen.findByText("Anne CHEVALIER");
    fireEvent.click(item);

    expect(naviguer).toHaveBeenCalledWith("/prospect/p1/fiche");
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("ouvre la fiche d'un lead sélectionné", async () => {
    rechercher.mockResolvedValue({
      elements: [{ id: "l1", nom: "Petit", prenom: "Julien", statut: "lead" }],
    });
    afficher();
    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), { target: { value: "petit" } });

    const item = await screen.findByText("Julien PETIT");
    fireEvent.click(item);

    /* Un lead a sa fiche, puisque le foyer peut en porter un. La palette lit
       le chemin PARTAGÉ, elle n'en tient pas de copie. */
    expect(naviguer).toHaveBeenCalledWith("/lead/l1/fiche");
  });

  it("une personne déjà cliente s'ouvre sur la fiche prospect", async () => {
    rechercher.mockResolvedValue({
      elements: [{ id: "c1", nom: "Blanc", prenom: "Catherine", statut: "client" }],
    });
    afficher();
    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), { target: { value: "blanc" } });

    const item = await screen.findByText("Catherine BLANC");
    fireEvent.click(item);

    expect(naviguer).toHaveBeenCalledWith("/prospect/c1/fiche");
  });

  it("n'interroge pas l'API tant que rien n'est saisi", () => {
    afficher();
    expect(rechercher).not.toHaveBeenCalled();
  });

  // Pendant le fetch, la liste ne reste pas muette (ni résultats ni
  // message), et une erreur n'affiche pas « Aucun résultat. », faux et
  // trompeur.
  it("affiche « Recherche... » pendant le fetch", async () => {
    rechercher.mockImplementation(() => new Promise(() => {}));
    afficher();
    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), { target: { value: "cheval" } });

    expect(await screen.findByText("Recherche…")).toBeInTheDocument();
    expect(screen.queryByText("Aucun résultat.")).not.toBeInTheDocument();
  });

  it("distingue l'échec de la recherche du vide", async () => {
    rechercher.mockRejectedValue(new Error("panne"));
    afficher();
    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), { target: { value: "cheval" } });

    expect(await screen.findByText(/La recherche a échoué/)).toBeInTheDocument();
    expect(screen.queryByText("Aucun résultat.")).not.toBeInTheDocument();
  });

  // `debounced` se réinitialise à la fermeture, comme `query`. Sinon le
  // cache TanStack Query pour l'ancien terme reste valide, et une
  // réouverture réaffiche les résultats
  // périmés instantanément (avant même que le debounce ne rattrape le champ
  // vidé). `CommandPalette` reste monté pendant tout le cycle (seul le
  // contenu du `Dialog` se démonte), donc son état persiste : c'est
  // reproductible sans mock de timer.
  it("ne réaffiche pas de résultats périmés après une fermeture puis réouverture", async () => {
    rechercher.mockResolvedValue({
      elements: [{ id: "p1", nom: "Chevalier", prenom: "Anne", statut: "prospect" }],
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onOpenChange = vi.fn();
    const arbre = (open: boolean) => (
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <CommandPalette open={open} onOpenChange={onOpenChange} />
        </MemoryRouter>
      </QueryClientProvider>
    );
    const { rerender } = render(arbre(true));
    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), { target: { value: "cheval" } });
    await screen.findByText("Anne CHEVALIER");

    rerender(arbre(false));
    rerender(arbre(true));

    expect(screen.queryByText("Anne CHEVALIER")).not.toBeInTheDocument();
    expect(screen.getByText("Tapez pour rechercher.")).toBeInTheDocument();
  });
});
