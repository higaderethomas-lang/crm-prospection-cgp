/**
 * Côté /crm : sous une recherche ou un
 * filtre, une liste vide dit « Aucun résultat », pas « Aucun prospect » ni
 * « Aucun client », qui affirmaient un portefeuille vide. Les leads le
 * disaient déjà (« Aucun lead ne correspond »).
 */
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const moi = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  const pagineVide = { elements: [], total: 0, page: 1, par_page: 25 };
  const potentielVide = {
    montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0,
  };
  return {
    ...original,
    referentielConseillers: async () => ({ elements: [] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerLeads: async () => pagineVide,
    listerProspects: async () => pagineVide,
    statsProspection: async () => ({
      leads: 0, appeles: 0, decroches: 0, taux_decroche_pct: 0,
      rdv_pris: 0, taux_rdv_pct: 0, nb_actifs: 0, nb_archives: 0,
    }),
    kanban: async () => ({
      etapes: [],
      totaux: { ...potentielVide, nb_contrats: 0, nb_prospects: 0 },
    }),
    listerClients: async () => pagineVide,
    statsClients: async () => ({ ...potentielVide, ca_estime: null, nb_clients: 0 }),
    listerAffaires: async () => pagineVide,
    statsAffaires: async () => ({ ...potentielVide, ca_estime: null, nb_affaires: 0 }),
    listerAffairesEnCours: async () => ({ elements: [], total: 0 }),
    moi: () => moi(),
  };
});

import CRM from "@/pages/CRM";

function renderCRM(entree: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entree]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  moi.mockResolvedValue({ borne_au_portefeuille: false });
});

describe("l'état vide sous filtre", () => {
  // « Clients signés » retiré : la règle se tient sur
  // Prospects, l'autre liste de personnes du CRM.
  it("prospects filtrés sur un conseiller : « Aucun résultat »", async () => {
    renderCRM("/crm?tab=prospects&conseiller=c-2");
    expect(await screen.findByText("Aucun résultat.")).toBeInTheDocument();
    expect(screen.queryByText("Aucun prospect.")).toBeNull();
  });

  it("sans filtre, la liste vide dit encore « Aucun prospect »", async () => {
    renderCRM("/crm?tab=prospects");
    expect(await screen.findByText("Aucun prospect.")).toBeInTheDocument();
  });
});
