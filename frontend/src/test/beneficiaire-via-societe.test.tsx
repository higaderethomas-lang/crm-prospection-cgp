/**
 * Un bénéficiaire effectif se rattache EN DIRECT ou VIA UNE SOCIÉTÉ : le
 * bénéficiaire peut être la holding, pas la personne physique.
 *
 * Le même choix que pour la détention des sociétés. La voie « société » ne
 * crée rien : elle rattache une morale déjà en base par le chemin distinct
 * du serveur (`/beneficiaires/rattacher`).
 *
 * Roster fictif : Paul Lefort (dirigeant), Lefort Participations (holding),
 * Boucher Immobilier (la SCI dont on renseigne les bénéficiaires).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  listerSocietes: vi.fn(),
  creerBeneficiaire: vi.fn(),
  rattacherBeneficiaire: vi.fn(),
}));

import { AjouterBeneficiaireModal } from "@/components/societe/AjouterBeneficiaireModal";
import {
  creerBeneficiaire, listerSocietes, rattacherBeneficiaire,
} from "@/lib/api-base-client";

const SOCIETES_DU_DIRIGEANT = [
  { id: "hold-1", nom: "Lefort Participations", statut: "client", societe_origine_id: null },
  { id: "sci-1", nom: "Boucher Immobilier", statut: "client", societe_origine_id: null },
];

function monter() {
  vi.mocked(listerSocietes).mockResolvedValue(SOCIETES_DU_DIRIGEANT);
  const onCree = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AjouterBeneficiaireModal
        societeId="sci-1" dirigeantId="dir-1" ouverte
        onFermer={vi.fn()} onCree={onCree}
      />
    </QueryClientProvider>,
  );
  return onCree;
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.clearAllMocks());

describe("Bénéficiaire effectif en direct ou via une société", () => {
  it("ouvre sur la personne physique, et offre la voie « via une société »", () => {
    monter();
    expect(screen.getByRole("radio", { name: "En direct : une personne physique" }))
      .toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("radio", { name: "Via une société existante" }))
      .toHaveAttribute("aria-checked", "false");
    expect(screen.getByText("Nom")).toBeInTheDocument();
  });

  it("la voie société propose les sociétés du dirigeant, SAUF celle-ci", async () => {
    monter();
    fireEvent.click(screen.getByRole("radio", { name: "Via une société existante" }));
    await waitFor(() => expect(vi.mocked(listerSocietes)).toHaveBeenCalledWith("dir-1"));
    // Le formulaire de personne a disparu : on ne crée personne par ici.
    expect(screen.queryByText("Prénom")).toBeNull();

    fireEvent.keyDown(await screen.findByRole("combobox", { name: "Société bénéficiaire" }), { key: "Enter" });
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["Lefort Participations"]);
  });

  it("« le bénéficiaire, c'est la holding » : rattache la société avec sa part, sans rien créer", async () => {
    vi.mocked(rattacherBeneficiaire).mockResolvedValue({ personne_id: "hold-1", beneficiaire_id: "lien-9" });
    const onCree = monter();
    fireEvent.click(screen.getByRole("radio", { name: "Via une société existante" }));

    // Gris tant qu'aucune société n'est choisie.
    const bouton = screen.getByRole("button", { name: "Rattacher" });
    expect(bouton).toBeDisabled();

    fireEvent.keyDown(await screen.findByRole("combobox", { name: "Société bénéficiaire" }), { key: "Enter" });
    fireEvent.keyDown(await screen.findByRole("option", { name: "Lefort Participations" }), { key: "Enter" });
    fireEvent.change(screen.getByLabelText("% détenu"), { target: { value: "95" } });
    await waitFor(() => expect(bouton).toBeEnabled());
    fireEvent.click(bouton);

    await waitFor(() =>
      expect(vi.mocked(rattacherBeneficiaire)).toHaveBeenCalledWith("sci-1", "hold-1", "95"),
    );
    expect(vi.mocked(creerBeneficiaire)).not.toHaveBeenCalled();
    expect(onCree).toHaveBeenCalled();
  });
});
