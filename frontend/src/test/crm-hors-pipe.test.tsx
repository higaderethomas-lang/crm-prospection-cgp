/**
 * Une fiche créée pour un conjoint ne doit pas passer dans « perdu ».
 *
 * Déduire « perdu » de `etape === null` ne suffit pas : une personne
 * sans opportunité (le conjoint créé depuis un foyer) n'a pas d'étape
 * non plus, elle hériterait du badge « Perdu » et du bouton « Réactiver »,
 * qui n'annulerait rien. L'état se lit sur `statut_opportunite`.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import CRM from "@/pages/CRM";
import type { Prospect } from "@/lib/api-types";

const prospectsMock = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  // La page CRM monte ses quatre onglets d'un coup : chacun demande sa liste,
  // ses compteurs et les référentiels du filtre. Seule la liste Prospects est
  // jugée ici, le reste partait sur le réseau. Doublés vides.
  const pagineVide = { elements: [], total: 0, page: 1, par_page: 25 };
  const potentielVide = {
    montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0,
  };
  return {
    ...original,
    moi: async () => ({
      id: "u1", email: "dev@crm.local", nom: "Dev", prenom: "Compte",
      role_global: null,
    }),
    referentielConseillers: async () => ({ elements: [] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerLeads: async () => pagineVide,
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
    listerProspects: () => prospectsMock(),
  };
});

function prospect(surcharges: Partial<Prospect> = {}): Prospect {
  return {
    id: "p1", civilite: "Mme", nom: "WEBER", prenom: "Gisèle",
    telephone: null, email: null, conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: null, heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null,
    profil: { objectifs: [] }, photo_url: null,
    rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

function renderListeProspects(elements: Prospect[]) {
  prospectsMock.mockResolvedValue({
    elements, total: elements.length, page: 1, par_page: 25,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/crm?tab=prospects"]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Liste Prospects : une personne sans opportunité n'est pas perdue", () => {
  it("le conjoint sans opportunité n'a ni badge Perdu ni bouton Réactiver", async () => {
    renderListeProspects([
      prospect({
        id: "conjoint", nom: "WEBER", prenom: "Pierre",
        etape: null, opportunite_id: null, statut_opportunite: null,
      }),
    ]);
    await waitFor(() => expect(screen.getByText("Pierre WEBER")).toBeInTheDocument());
    expect(screen.queryByText("Perdu")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Réactiver/ })).not.toBeInTheDocument();
    expect(screen.getByText("Hors pipe")).toBeInTheDocument();
  });

  it("le prospect vraiment perdu garde son badge et son bouton Réactiver", async () => {
    renderListeProspects([
      prospect({
        id: "perdu", nom: "BOUVIER", prenom: "Wilfrid",
        etape: null, opportunite_id: null, statut_opportunite: "perdue",
        issue_perte: "report", commentaire_perte: "À revoir en janvier.",
      }),
    ]);
    await waitFor(() => expect(screen.getByText("Wilfrid BOUVIER")).toBeInTheDocument());
    expect(screen.getByText("Report")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Réactiver/ })).toBeInTheDocument();
  });
});
