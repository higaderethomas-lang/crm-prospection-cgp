/**
 * Étape d'entrée à la création d'un prospect.
 *
 * Pas de choix d'étape à la création : un prospect démarre forcément au
 * R-1. Le choix d'étape reste à la promotion d'un lead (Passer en prospect,
 * R0 à R2).
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

const creerProspectMock = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    // La modale offre de choisir le conseiller du prospect, et charge le
    // référentiel pour cela. Ce n'est pas ce qui est jugé ici : liste vide,
    // le champ reste sur son défaut et rien ne part sur le réseau.
    referentielConseillers: async () => ({ elements: [] }),
    // Le conseiller connecté se présélectionne depuis /moi :
    // doublé pour la garde fetch, et sans effet ici, le référentiel vide ne
    // permet aucune présélection.
    moi: async () => ({
      id: "u-moi", email: "hector@exemple.fr", nom: "MASSON", prenom: "Hector",
      role_global: null,
    }),
    creerProspect: (corps: unknown) => creerProspectMock(corps),
    // La modale cherche les doublons avant de créer.
    verifierDoublons: async () => ({ doublons: [] }),
  };
});

import { AddProspectModal } from "@/components/crm/AddProspectModal";

function renderModale() {
  creerProspectMock.mockResolvedValue({ id: "p1" });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AddProspectModal open onClose={vi.fn()} cabinets={[]} />
    </QueryClientProvider>,
  );
}

function remplirIdentite() {
  fireEvent.change(screen.getByLabelText("Prénom *"), {
    target: { value: "Hector" },
  });
  fireEvent.change(screen.getByLabelText("Nom *"), {
    target: { value: "MASSON" },
  });
}

describe("AddProspectModal : le prospect démarre toujours au R-1", () => {
  it("envoie R-1, sans offrir de choix", async () => {
    renderModale();
    remplirIdentite();
    expect(screen.queryByLabelText("Étape d'entrée")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(creerProspectMock).toHaveBeenCalledWith(
        expect.objectContaining({ etape: "r_moins_1" }),
      ),
    );
  });

  it("une seule colonne sous 640 px, deux au-delà", () => {
    renderModale();
    const grille = screen.getByLabelText("Nom *").closest(".grid");
    expect(grille).not.toBeNull();
    const classes = grille!.className.split(/\s+/);
    expect(classes).toContain("grid-cols-1");
    expect(classes).toContain("sm:grid-cols-2");
    expect(classes).not.toContain("grid-cols-2");
  });
});
