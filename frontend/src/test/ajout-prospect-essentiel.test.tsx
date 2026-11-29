/**
 * La fenêtre « Ajouter un prospect »
 * réduite à l'essentiel (civilité, prénom, NOM, téléphone, e-mail, origine,
 * date du prochain RDV). Code postal, ville, profession et « Notes /
 * objectifs » se complètent dans la fiche au R0 ; les colonnes restent en
 * base. Conseiller et cabinet restent pré-remplis (tests voisins).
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

describe("« Ajouter un prospect » réduit à l'essentiel", () => {
  it("ne montre plus code postal, ville, profession ni notes / objectifs", () => {
    renderModale();
    for (const libelle of ["Code postal", "Ville", "Profession", "Notes / objectifs"]) {
      expect(screen.queryByText(libelle)).toBeNull();
    }
  });

  it("garde civilité, prénom, NOM, téléphone, e-mail, origine, date du prochain RDV, conseiller", () => {
    renderModale();
    for (const libelle of [
      "Civilité", "Prénom *", "Nom *", "Téléphone", "Email", "Origine",
      "Date prochain RDV", "Conseiller",
    ]) {
      expect(screen.getByText(libelle)).toBeTruthy();
    }
  });

  it("dans l'ordre du retour, conseiller pré-rempli ensuite", () => {
    renderModale();
    const libelles = Array.from(document.querySelectorAll("label")).map((l) => l.textContent);
    const ordre = [
      "Civilité", "Prénom *", "Nom *", "Téléphone", "Email", "Origine",
      "Date prochain RDV", "Conseiller",
    ];
    expect(libelles.filter((l) => ordre.includes(l ?? ""))).toEqual(ordre);
  });

  it("n'envoie plus les champs retirés", async () => {
    renderModale();
    fireEvent.change(screen.getByLabelText("Prénom *"), { target: { value: "Hector" } });
    fireEvent.change(screen.getByLabelText("Nom *"), { target: { value: "MASSON" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    await waitFor(() => expect(creerProspectMock).toHaveBeenCalled());
    const corps = creerProspectMock.mock.calls[0][0] as Record<string, unknown>;
    for (const champ of ["ville", "code_postal", "profession", "notes_objectifs"]) {
      expect(corps).not.toHaveProperty(champ);
    }
  });
});
