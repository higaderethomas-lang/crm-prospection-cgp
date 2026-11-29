/**
 * L'onglet Prospects ne montre plus ce qui est sorti du pipe.
 *
 * Un prospect perdu, en pause ou hors pipe n'apparaît pas sur le tableau des
 * prospects. Trois populations masquées.
 *
 * Ce que ces tests tiennent, c'est le PARAMÈTRE envoyé au serveur, pas les
 * lignes rendues : le masquage doit rester serveur. Le jour où quelqu'un le
 * réécrit en filtrant le tableau à l'écran, la liste mentira sur son total
 * et sur ses pages suivantes, et ces tests tomberont.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import CRM from "@/pages/CRM";

const listerProspectsMock = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  // La page CRM monte ses quatre onglets d'un coup : chacun demande sa liste,
  // ses compteurs et les référentiels du filtre. Rien de tout cela n'est jugé
  // ici - seuls les paramètres de `listerProspects` le sont - et tout partait
  // sur le réseau. Doublés vides : l'écran rend ses en-têtes et ses états
  // vides, sans joindre l'API.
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
    listerProspects: (params: unknown) => listerProspectsMock(params),
  };
});

function rendre() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/crm?tab=prospects"]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Les paramètres de la DERNIÈRE requête de liste (hors requête du badge,
 *  qui porte `par_page: 1`). */
/* Le menu s'ouvre au clavier : Radix réagit à `pointerdown`, que jsdom ne
   sait pas produire. C'est de toute façon le chemin que l'accessibilité doit
   garantir. */

function derniersParametres(): Record<string, unknown> {
  const appels = listerProspectsMock.mock.calls
    .map((c) => c[0] as Record<string, unknown>)
    .filter((p) => p?.par_page !== 1);
  return appels[appels.length - 1] ?? {};
}

beforeEach(() => {
  listerProspectsMock.mockReset();
  listerProspectsMock.mockResolvedValue({
    elements: [], total: 0, page: 1, par_page: 25,
  });
});

describe("Vue par défaut de l'onglet Prospects", () => {
  it("écarte perdus et mis en pause", async () => {
    rendre();
    await waitFor(() => expect(listerProspectsMock).toHaveBeenCalled());
    expect(derniersParametres().actifs).toBe(true);
  });

  it("plus aucun filtre ne les redemande : le menu ne porte que les étapes", async () => {
    /** Le menu ne filtre que par étapes. Les trois entrées qui redemandaient les populations
     *  masquées (Perdus, En pause, Hors pipe) sortent du menu. Elles sont
     *  donc SANS AUCUN CHEMIN D'ACCÈS depuis l'écran, et c'est acté : ce
     *  test l'atteste au lieu de le regretter en silence.
     *
     *  Le masquage serveur, lui, ne bouge pas (test précédent) : c'est ce
     *  qui rend le total et les pages honnêtes. */
    rendre();
    await waitFor(() => expect(listerProspectsMock).toHaveBeenCalled());

    fireEvent.keyDown(screen.getByRole("button", { name: /Filtrer/ }), {
      key: "Enter",
    });
    await screen.findByRole("menuitemradio", { name: /Tous/ });

    for (const sorti of [/Perdus/, /En pause/, /Hors pipe/]) {
      expect(screen.queryByRole("menuitemradio", { name: sorti })).toBeNull();
    }
  });

  it("une recherche lève le masque", async () => {
    /** Chercher quelqu'un par son nom est un geste ciblé : un CRM qui répond
     *  « aucun résultat » sur une personne qu'il détient est cassé. La ligne
     *  trouvée porte son badge de perte, elle ne se confond pas avec une
     *  affaire vivante. */
    rendre();
    await waitFor(() => expect(listerProspectsMock).toHaveBeenCalled());

    fireEvent.change(screen.getByPlaceholderText(/Rechercher/), {
      target: { value: "Higadere" },
    });

    await waitFor(() =>
      expect(derniersParametres().recherche).toBeTruthy(),
    );
    expect(derniersParametres().actifs).toBeUndefined();
  });
});
