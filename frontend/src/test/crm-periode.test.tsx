/**
 * « CRM & prospection » : pas d'onglet « Clients signés », et une période Tout /
 * Année / Mois / Semaine / Jour sur les quatre
 * onglets, qui borne les tuiles ET les listes. « Tout » par défaut.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { plageSegment } from "@/lib/analytics";

const pagineVide = { elements: [], total: 0, page: 1, par_page: 25 };
const potentielVide = { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 };
const appels = vi.hoisted(() => ({
  leads: vi.fn(), prospects: vi.fn(), kanban: vi.fn(),
  affaires: vi.fn(), enCours: vi.fn(), statsAffaires: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    referentielConseillers: async () => ({ elements: [] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerLeads: async (p: unknown) => { appels.leads(p); return pagineVide; },
    listerProspects: async (p: unknown) => { appels.prospects(p); return pagineVide; },
    statsProspection: async () => ({
      leads: 0, appeles: 0, decroches: 0, taux_decroche_pct: 0,
      rdv_pris: 0, taux_rdv_pct: 0, nb_actifs: 0, nb_archives: 0,
    }),
    kanban: async (p: unknown) => {
      appels.kanban(p);
      return { etapes: [], totaux: { ...potentielVide, nb_contrats: 0, nb_prospects: 0 } };
    },
    listerAffaires: async (p: unknown) => { appels.affaires(p); return pagineVide; },
    statsAffaires: async (p: unknown) => {
      appels.statsAffaires(p);
      return { ...potentielVide, ca_estime: null, nb_affaires: 0 };
    },
    listerAffairesEnCours: async (p: unknown) => { appels.enCours(p); return { elements: [], total: 0 }; },
    moi: async () => ({ borne_au_portefeuille: false }),
  };
});

import CRM from "@/pages/CRM";

function renderCRM(entree = "/crm") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entree]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const dernier = (fn: ReturnType<typeof vi.fn>) => fn.mock.calls.at(-1)?.[0] as Record<string, unknown>;

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
});

describe("CRM & prospection : période sur les deux onglets", () => {
  it("« Tout » par défaut : aucune borne envoyée", async () => {
    renderCRM();
    expect(screen.getByRole("button", { name: "Tout" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(appels.leads).toHaveBeenCalled());
    expect(dernier(appels.leads).date_debut).toBeUndefined();
    expect(dernier(appels.leads).date_fin).toBeUndefined();
  });

  it("« Mois » borne la liste des leads au mois en cours", async () => {
    renderCRM();
    fireEvent.click(screen.getByRole("button", { name: "Mois" }));
    const attendu = plageSegment("mois", new Date());
    await waitFor(() => expect(dernier(appels.leads)).toMatchObject(attendu));
    expect(screen.getByRole("button", { name: "Mois" })).toHaveAttribute("aria-pressed", "true");
  });

  it("la période de l'adresse vaut pour Prospects", async () => {
    renderCRM("/crm?tab=prospects&periode=semaine");
    const attendu = plageSegment("semaine", new Date());
    await waitFor(() => expect(dernier(appels.prospects)).toMatchObject(attendu));
    expect(screen.getByRole("button", { name: "Semaine" })).toHaveAttribute("aria-pressed", "true");
  });

  it("la période reste posée au retour d'une fiche, dont le lien ne la porte pas", async () => {
    const { unmount } = renderCRM();
    fireEvent.click(screen.getByRole("button", { name: "Mois" }));
    unmount();
    renderCRM("/crm?tab=prospects");
    expect(screen.getByRole("button", { name: "Mois" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(dernier(appels.prospects)).toMatchObject(plageSegment("mois", new Date())));
  });

  it("une période inconnue de l'adresse retombe sur « Tout »", () => {
    renderCRM("/crm?periode=decennie");
    expect(screen.getByRole("button", { name: "Tout" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("onglets retirés", () => {
  it("trois onglets, et un ancien lien ?tab=affaires ouvre Leads", () => {
    renderCRM("/crm?tab=affaires");
    const onglets = screen.getAllByRole("tab");
    expect(onglets.map((n) => n.textContent?.replace(/[\d-]+$/, "").trim())).toEqual([
      "Leads", "Prospects", "Pipe commercial",
    ]);
    expect(onglets[0]).toHaveAttribute("aria-selected", "true");
  });

  it("?tab=pipe ouvre le pipe commercial", () => {
    renderCRM("/crm?tab=pipe");
    expect(screen.getByRole("tab", { name: /Pipe commercial/ })).toHaveAttribute("aria-selected", "true");
  });
});
