/**
 * Onglet Leads de la page CRM :
 * - « Hors cible » et « Opposition » archivent le lead, qui n'a
 *   plus de chemin d'accès dans l'écran : le geste se confirme ;
 * - une relance d'une autre année porte son année, une relance
 *   échue se voit ;
 * - un conseiller borné à son portefeuille n'a pas la barre de
 *   filtres d'équipe, et l'état vide sous filtre ne parle pas d'importer.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Lead } from "@/lib/api-types";

const listerLeads = vi.fn();
const moi = vi.fn();
const modifierLead = vi.fn();
const enregistrerAppelLead = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  // Même décor que `crm-leads-programmer-date.test.tsx` : la page monte ses
  // onglets d'un coup, tout ce qui n'est pas jugé est doublé vide.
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
    enregistrerAppelLead: (id: string, corps: unknown) => enregistrerAppelLead(id, corps),
  };
});

import CRM from "@/pages/CRM";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Lemaire", prenom: "Daniel",
    date_naissance: null, telephone: "06 10 20 30 40", email: "d.lemaire@exemple.fr",
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  } as Lead;
}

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

beforeEach(() => {
  vi.clearAllMocks();
  moi.mockResolvedValue({ borne_au_portefeuille: false });
});

describe("un statut terminal se confirme", () => {
  /* Le statut n'est pas choisi dans une liste : il découle de l'appel
     enregistré (journal). Les deux résultats qui ferment le lead
     passent par une confirmation dans le formulaire du menu de la pastille,
     et rien ne part avant « Enregistrer ». */
  async function choisirResultat(libelle: string) {
    listerLeads.mockResolvedValue({ elements: [lead()], total: 1, page: 1, par_page: 25 });
    enregistrerAppelLead.mockResolvedValue(lead({ statut_lead: "hors_cible", archive: true }));
    renderCRM();
    const ligne = (await screen.findByText(/LEMAIRE/)).closest("tr") as HTMLElement;
    fireEvent.click(within(ligne).getByRole("button", { name: /^Statut de Daniel LEMAIRE/ }));
    fireEvent.click(await screen.findByRole("button", { name: libelle }));
  }

  it("« Hors cible » demande confirmation, rien ne part avant", async () => {
    await choisirResultat("Hors cible");
    expect(await screen.findByText(/Le lead sera exclu de la prospection/)).toBeInTheDocument();
    expect(enregistrerAppelLead).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(enregistrerAppelLead).toHaveBeenCalledWith("l1", { resultat: "hors_cible" }),
    );
  });

  it("« Opposition » prévient que le numéro est bloqué", async () => {
    await choisirResultat("Opposition");
    expect(await screen.findByText(/bloqué définitivement/)).toBeInTheDocument();
    expect(enregistrerAppelLead).not.toHaveBeenCalled();
  });

  it("« Retour » laisse le lead tel quel", async () => {
    await choisirResultat("Hors cible");
    fireEvent.click(await screen.findByRole("button", { name: "Retour" }));
    expect(enregistrerAppelLead).not.toHaveBeenCalled();
  });

  it("un résultat sans exigence part sans confirmation", async () => {
    await choisirResultat("Messagerie");
    await waitFor(() =>
      expect(enregistrerAppelLead).toHaveBeenCalledWith("l1", { resultat: "messagerie" }),
    );
    expect(screen.queryByText(/Confirmer \?/)).toBeNull();
  });
});

describe("la relance dit son année et son retard", () => {
  it("une relance échue d'une autre année porte l'année, en rouge", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "a_rappeler", date_relance: "2020-01-01" })],
      total: 1, page: 1, par_page: 25,
    });
    renderCRM();
    const bouton = await screen.findByRole("button", { name: /Relance 01\/01\/2020/ });
    expect(bouton.className).toContain("text-destructive");
  });

  it("une relance à venir reste sobre", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({ statut_lead: "a_rappeler", date_relance: "2099-03-04" })],
      total: 1, page: 1, par_page: 25,
    });
    renderCRM();
    const bouton = await screen.findByRole("button", { name: /Relance 04\/03\/2099/ });
    expect(bouton.className).not.toContain("text-destructive");
  });
});

describe("la barre de filtres d'équipe", () => {
  it("masquée pour qui ne voit que son portefeuille", async () => {
    moi.mockResolvedValue({ borne_au_portefeuille: true });
    listerLeads.mockResolvedValue({ elements: [lead()], total: 1, page: 1, par_page: 25 });
    renderCRM();
    await screen.findByText(/LEMAIRE/);
    await waitFor(() => expect(moi).toHaveBeenCalled());
    expect(screen.queryByText("Tous les conseillers")).toBeNull();
  });

  it("présente pour un titulaire", async () => {
    listerLeads.mockResolvedValue({ elements: [lead()], total: 1, page: 1, par_page: 25 });
    renderCRM();
    expect(await screen.findByText("Tous les conseillers")).toBeInTheDocument();
  });

  it("sous un filtre d'équipe, l'état vide ne propose pas d'importer", async () => {
    listerLeads.mockResolvedValue({ elements: [], total: 0, page: 1, par_page: 25 });
    renderCRM("/crm?conseiller=c-2");
    expect(await screen.findByText("Aucun lead ne correspond.")).toBeInTheDocument();
  });
});

/* À 1 280 px barre DÉPLIÉE (974 px de cadre), l'onglet Leads ne défile
   pas. jsdom ne mesure pas : on lit
   les paliers posés sur le cadre (la carte porte `container-type`). */
describe("l'onglet Leads tient dans 974 px de cadre", () => {
  /* Des paliers fixes (96, 80, 88 px) couperaient la seule colonne remplie
     à 80 px. Le nom et l'entreprise se
     tronquent dans une grille `minmax(0, 1fr)` qui ne réclame rien
     au minimum ; le commentaire ne fixe pas la colonne (`w-0 min-w-full`).
     Mesuré dans Chromium à 974 px de cadre : pas de défilement. */
  it("Lead, entreprise et commentaire se tronquent sans palier fixe", async () => {
    listerLeads.mockResolvedValue({
      elements: [lead({
        entreprise: "Lemaire Capital",
        dernier_appel: {
          resultat: "messagerie", appele_le: "2026-11-10T09:00:00Z",
          auteur_nom: "Guy SPIER", commentaire: "Rappeler plus tard", date_prevue: null,
        },
      })],
      total: 1, page: 1, par_page: 25,
    });
    renderCRM();
    const nom = await screen.findByText(/LEMAIRE/);
    for (const texte of [nom, screen.getByText("Lemaire Capital")]) {
      expect(texte.className).toContain("truncate");
      expect(texte.className).not.toMatch(/max-w-\[/);
      expect(texte.parentElement!.className).toContain("grid-cols-[minmax(0,1fr)]");
    }
    const commentaire = screen.getByText("Rappeler plus tard");
    expect(commentaire.className).toMatch(/\bw-0 min-w-full truncate\b/);
    expect(commentaire.className).not.toMatch(/max-w-\[/);
  });

  it("l'intitulé « Prochaine action » passe à la ligne", async () => {
    listerLeads.mockResolvedValue({ elements: [lead()], total: 1, page: 1, par_page: 25 });
    renderCRM();
    const entete = await screen.findByRole("columnheader", { name: "Prochaine action" });
    expect(entete.className).toMatch(/\bwhitespace-normal\b/);
    expect(entete.className).not.toMatch(/\bwhitespace-nowrap\b/);
  });
});
