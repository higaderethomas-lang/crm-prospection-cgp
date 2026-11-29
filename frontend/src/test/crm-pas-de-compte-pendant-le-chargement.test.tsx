/**
 * Pendant le chargement du CRM, le pied du tableau des leads ne dit pas
 * « Chargement… » et « 0 résultat » en même temps. Aucun compte tant que
 * la liste charge.
 */
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  const jamais = () => new Promise<never>(() => {});
  const potentielVide = {
    montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0,
  };
  return {
    ...original,
    moi: async () => ({ borne_au_portefeuille: true }),
    referentielConseillers: async () => ({ elements: [] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerLeads: jamais,
    listerProspects: jamais,
    statsProspection: jamais,
    kanban: async () => ({ etapes: [], totaux: { ...potentielVide, nb_contrats: 0, nb_prospects: 0 } }),
    listerClients: jamais,
    statsClients: jamais,
    listerAffaires: jamais,
    statsAffaires: jamais,
    listerAffairesEnCours: async () => ({ elements: [], total: 0 }),
  };
});

import CRM from "@/pages/CRM";
import { TablePagination } from "@/components/crm/TablePagination";

describe("pas de « 0 résultat » sous « Chargement… »", () => {
  it("onglet Leads en cours de chargement", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/crm?tab=leads"]}>
          <CRM />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect((await screen.findAllByText("Chargement…")).length).toBeGreaterThan(0);
    expect(screen.queryByText(/^0 résultat/)).toBeNull();
  });

  it("un total inconnu ne s'affiche pas ; connu, il se compte", () => {
    const { rerender } = render(<TablePagination total={undefined} page={1} onPageChange={() => {}} />);
    expect(screen.queryByText(/résultat/)).toBeNull();
    rerender(<TablePagination total={0} page={1} onPageChange={() => {}} />);
    expect(screen.getByText("0 résultat")).toBeInTheDocument();
  });
});
