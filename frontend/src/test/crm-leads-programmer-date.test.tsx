/**
 * Onglet Leads, colonne Action : "Programmer une date"
 * pour le statut À relancer (code a_rappeler), en plus des cas déjà couverts
 * (Planifier RDV, Désarchiver). Injoignable (ex-Répondeur) exclu : ces leads
 * sont rappelés tous les jours, une date
 * de relance programmée n'a pas de sens.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { Lead } from "@/lib/api-types";

const listerLeads = vi.fn();
const moi = vi.fn();
const modifierLead = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  // La page CRM monte ses quatre onglets d'un coup : chacun demande sa liste,
  // ses compteurs et les référentiels du filtre. Seul l'onglet Leads est jugé
  // ici, le reste partait sur le réseau. Doublés vides.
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
    listerLeads: (params: unknown) => listerLeads(params),
    moi: () => moi(),
    modifierLead: (id: string, corps: unknown) => modifierLead(id, corps),
  };
});

import CRM from "@/pages/CRM";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Petit", prenom: "Julien",
    date_naissance: null, telephone: "06 10 20 30 40", email: "j.petit@exemple.fr",
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  } as Lead;
}

function renderCRM() {
  moi.mockResolvedValue({});
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/crm"]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("onglet Leads, colonne Action : Programmer une date", () => {
  it("statut Injoignable : tiret, pas de relance à programmer (rappelé tous les jours)", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "injoignable" })], total: 1, page: 1, par_page: 25,
    });
    renderCRM();

    await screen.findByText(/PETIT/);
    expect(screen.queryByRole("button", { name: /Programmer une date/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Relance/ })).not.toBeInTheDocument();
  });

  it("statut À rappeler sans date : bouton Programmer une date (au lieu du tiret)", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "a_rappeler", date_relance: null })], total: 1, page: 1, par_page: 25,
    });
    renderCRM();

    await screen.findByText(/PETIT/);
    expect(screen.getByRole("button", { name: /Programmer une date/ })).toBeInTheDocument();
  });

  it("statut À rappeler avec date : bouton Relance {date}, cliquable (reprogrammable)", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "a_rappeler", date_relance: "2026-08-20" })], total: 1, page: 1, par_page: 25,
    });
    renderCRM();

    await screen.findByText(/PETIT/);
    expect(screen.getByRole("button", { name: /Relance 20\/08\/2026/ })).toBeInTheDocument();
  });

  it("clic sur Programmer une date (À rappeler) : ouvre la modale, confirmer pose la date", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "a_rappeler" })], total: 1, page: 1, par_page: 25,
    });
    modifierLead.mockResolvedValue(lead({ statut_lead: "a_rappeler", date_relance: "2099-08-25" }));
    renderCRM();

    fireEvent.click(await screen.findByRole("button", { name: /Programmer une date/ }));
    fireEvent.change(screen.getByLabelText(/Date de relance/), {
      target: { value: "2099-08-25" },
    });
    /* « CONFIRMER », PLUS « ENREGISTRER » : RelanceModal ne crée
       rien et n'édite aucun formulaire, elle fait passer un lead au statut
       « à rappeler » - le geste de PlanifierRDVModal et de MoveStepModal.
       Le nom du test disait déjà « confirmer ». */
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));

    await waitFor(() =>
      expect(modifierLead).toHaveBeenCalledWith("l1", { date_relance: "2099-08-25" }),
    );
  });

  it("clic sur Relance {date} (À rappeler avec date) : rouvre la modale préremplie", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "a_rappeler", date_relance: "2026-08-20" })], total: 1, page: 1, par_page: 25,
    });
    renderCRM();

    fireEvent.click(await screen.findByRole("button", { name: /Relance 20\/08\/2026/ }));

    expect(screen.getByLabelText(/Date de relance/)).toHaveValue("20/08/2026");
  });

  it("statut Nouveau : tiret, inchangé", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "nouveau" })], total: 1, page: 1, par_page: 25,
    });
    renderCRM();

    await screen.findByText(/PETIT/);
    expect(screen.queryByRole("button", { name: /Programmer une date/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Relance/ })).not.toBeInTheDocument();
  });
});
