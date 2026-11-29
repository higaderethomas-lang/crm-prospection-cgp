/**
 * « appliqué automatiquement à la
 * saisie [...] Le CGP n'a pas à corriger la casse. » La casse se forme à la
 * sortie du champ, et part au serveur sous cette forme. Particule de tête en
 * minuscules. Roster fermé.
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
    referentielConseillers: async () => ({ elements: [] }),
    moi: async () => ({
      id: "u-moi", email: "hector@exemple.fr", nom: "MASSON", prenom: "Hector",
      role_global: null,
    }),
    creerProspect: (corps: unknown) => creerProspectMock(corps),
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

describe("la casse se forme à la saisie", () => {
  it("« marie-charlotte » / « de la fontaine » deviennent « Marie-Charlotte » / « de LA FONTAINE » en quittant le champ", () => {
    renderModale();
    const prenom = screen.getByLabelText("Prénom *") as HTMLInputElement;
    const nom = screen.getByLabelText("Nom *") as HTMLInputElement;
    fireEvent.change(prenom, { target: { value: "marie-charlotte" } });
    fireEvent.blur(prenom);
    fireEvent.change(nom, { target: { value: "de la fontaine" } });
    fireEvent.blur(nom);
    expect(prenom.value).toBe("Marie-Charlotte");
    expect(nom.value).toBe("de LA FONTAINE");
    // Plus de capitales CSS : elles montreraient « DE LA FONTAINE ».
    expect(nom.className.split(/\s+/)).not.toContain("uppercase");
  });

  it("part au serveur sous sa forme", async () => {
    renderModale();
    const prenom = screen.getByLabelText("Prénom *");
    const nom = screen.getByLabelText("Nom *");
    fireEvent.change(prenom, { target: { value: "SERGE" } });
    fireEvent.blur(prenom);
    fireEvent.change(nom, { target: { value: "klein" } });
    fireEvent.blur(nom);
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(creerProspectMock).toHaveBeenCalledWith(
        expect.objectContaining({ prenom: "Serge", nom: "KLEIN" }),
      ),
    );
  });
});
