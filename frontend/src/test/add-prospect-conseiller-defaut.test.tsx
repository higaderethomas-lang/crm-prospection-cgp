/**
 * Le conseiller connecté est présélectionné dans « Ajouter un prospect ».
 *
 * Sans cela, « Non assigné » par défaut obligerait le conseiller connecté
 * à se choisir lui-même à chaque création.
 * Même doctrine que le cabinet : le champ montre le retenu en toutes
 * lettres et se change d'un clic. Le défaut ne se pose que si `/moi` est
 * dans le référentiel des conseillers - un profil hors référentiel laisse
 * « Non assigné », on ne devine pas.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

const creerProspectMock = vi.fn();
let idMoi = "u-moi";

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    referentielConseillers: async () => ({
      elements: [
        { id: "u-moi", prenom: "Hector", nom: "MASSON", cabinet_ids: [] },
        { id: "u-2", prenom: "Wilfrid", nom: "BOUVIER", cabinet_ids: [] },
      ],
    }),
    moi: async () => ({
      id: idMoi, email: "hector@exemple.fr", nom: "MASSON", prenom: "Hector",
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
    target: { value: "Paul" },
  });
  fireEvent.change(screen.getByLabelText("Nom *"), {
    target: { value: "LEFORT" },
  });
}

describe("AddProspectModal : le conseiller par défaut", () => {
  it("présélectionne le conseiller connecté, et l'envoie", async () => {
    idMoi = "u-moi";
    renderModale();
    // Le champ MONTRE le retenu : c'est ce qui rend le défaut honnête.
    expect(await screen.findByText("Hector MASSON")).toBeInTheDocument();
    remplirIdentite();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(creerProspectMock).toHaveBeenCalledWith(
        expect.objectContaining({ conseiller_id: "u-moi" }),
      ),
    );
  });

  it("laisse « Non assigné » quand le profil n'est pas au référentiel", async () => {
    idMoi = "u-hors-referentiel";
    renderModale();
    remplirIdentite();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() => expect(creerProspectMock).toHaveBeenCalled());
    expect(creerProspectMock).toHaveBeenCalledWith(
      expect.objectContaining({ conseiller_id: undefined }),
    );
  });
});
