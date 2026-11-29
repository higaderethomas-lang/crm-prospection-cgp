/**
 * Format des noms « Prénom NOM » partout : CRM, import de leads, allocations, salutations, fiche client. Affichage
 * seul, via `nomComplet`/`prenomAffiche` de `@/lib/noms`.
 */
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { Lead } from "@/lib/api-types";
import { fusionnerFiche, nomAffiche } from "@/pages/FicheClient";

describe("nomAffiche (FicheClient) : prénom formaté", () => {
  it("prénom en capitales, nom en minuscules : Prénom NOM", () => {
    const fiche = fusionnerFiche(
      {},
      {
        nom: "dupont", prenom: "MARIE", telephone: null, email: null,
        ville: null, code_postal: null, profession: null, notes_objectifs: null,
        date_naissance: null, conseiller_id: null,
      },
    );
    expect(nomAffiche(fiche, false)).toBe("Marie DUPONT");
  });
});

const listerLeads = vi.fn();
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
    lotActifEnrichissement: async () => null,
    listerLeads: (params: unknown) => listerLeads(params),
    moi: () => moi(),
  };
});

import CRM from "@/pages/CRM";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "Mme", nom: "dupont", prenom: "MARIE",
    date_naissance: null, telephone: "06 10 20 30 40", email: "m.dupont@exemple.fr",
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

function renderCRM() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/crm"]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("CRM, onglet Leads : cellule Prénom formatée", () => {
  it("un prénom saisi en capitales s'affiche en Prénom formaté, pas brut", async () => {
    moi.mockResolvedValue({});
    listerLeads.mockResolvedValue({
      elements: [lead()], total: 1, page: 1, par_page: 25,
    });
    renderCRM();

    await waitFor(() => expect(screen.getAllByText(/^Marie\b/)).not.toHaveLength(0));
    expect(screen.queryByText(/^MARIE\b/)).toBeNull();
  }, 10000);
});
