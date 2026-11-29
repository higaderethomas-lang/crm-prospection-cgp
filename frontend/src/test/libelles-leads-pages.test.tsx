/**
 * Libellés entre pages et Leads :
 * - à 1 280 px, la seule colonne remplie d'une page de leads (Société)
 *   se coupait à 80 px ; « Tous les leads » défilait de 74 px (mesuré dans
 *   Chromium, 974 px de cadre). Plus de borne fixe : les colonnes vides
 *   cèdent leur place, le conseiller se lit en initiales.
 * - « Patrimoine net » et « Supports financiers », un nom par
 *   chose, de la fiche à l'imprimé ; « Email » sur la fiche société comme sur
 *   la fiche personne.
 * Personnages du roster fictif : Maxime PERRIN, Guy SPIER, Gilles SOREL,
 * Anthony BOLTON.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Lead } from "@/lib/api-types";
import { repartitionFinanciere } from "@/lib/objectifs-r1";
import { libelleChampBilan } from "@/lib/champs-bilan";
import { SynthesePatrimoine } from "@/components/crm/SynthesePatrimoine";

const listerLeads = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  const pagineVide = { elements: [], total: 0, page: 1, par_page: 25 };
  const potentielVide = { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 };
  return {
    ...original,
    // Deux « GS » dans l'équipe : la règle des cartes du pipe les départage.
    referentielConseillers: async () => ({ elements: [
      { id: "c1", prenom: "Guy", nom: "SPIER" }, { id: "c3", prenom: "Gilles", nom: "SOREL" },
    ] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerProspects: async () => pagineVide,
    statsProspection: async () => ({
      leads: 0, appeles: 0, decroches: 0, taux_decroche_pct: 0, rdv_pris: 0, taux_rdv_pct: 0, nb_actifs: 0, nb_archives: 0,
    }),
    kanban: async () => ({ etapes: [], totaux: { ...potentielVide, nb_contrats: 0, nb_prospects: 0 } }),
    listerClients: async () => pagineVide,
    statsClients: async () => ({ ...potentielVide, ca_estime: null, nb_clients: 0 }),
    listerAffaires: async () => pagineVide,
    statsAffaires: async () => ({ ...potentielVide, ca_estime: null, nb_affaires: 0 }),
    listerAffairesEnCours: async () => ({ elements: [], total: 0 }),
    listerLeads: (params: unknown) => listerLeads(params),
    moi: async () => ({ borne_au_portefeuille: false }),
  };
});
vi.mock("@/components/crm/PreparerMailRdv", () => ({ PreparerMailRdv: () => null }));

import CRM from "@/pages/CRM";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: null, nom: "PERRIN", prenom: "Maxime", nature: "physique",
    date_naissance: null, telephone: "06 10 20 30 40", email: null,
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: "c1", conseiller_nom: "Guy SPIER",
    titre_poste: "Président", entreprise: "Perrin Holding", linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    dernier_appel: null, bloque_jusqu_au: null, opposition: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  } as Lead;
}

/** Une page de leads société : la raison sociale, rien d'autre. */
const societe = (id: string, nom: string) =>
  lead({ id, nature: "morale", prenom: "", nom, entreprise: nom, titre_poste: null } as Partial<Lead>);

async function rendre(leads: Lead[], attendu: string | RegExp) {
  listerLeads.mockResolvedValue({ elements: leads, total: leads.length, page: 1, par_page: 25 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/crm"]}><CRM /></MemoryRouter>
    </QueryClientProvider>,
  );
  return (await screen.findByText(attendu)).closest("tr") as HTMLElement;
}

const COLONNE = { dirigeant: 0, societe: 2 };

beforeEach(() => vi.clearAllMocks());

describe("la place va à la colonne qui porte l'information", () => {
  it("une page de leads société : la Société cède sa borne de 80 px, le Dirigeant vide ne réclame rien", async () => {
    const ligne = await rendre([societe("l1", "BOLTON CONSTRUCTION"), societe("l2", "FERREIRA RENOVATION")], "BOLTON CONSTRUCTION");
    const cellules = within(ligne).getAllByRole("cell");
    const nom = within(cellules[COLONNE.societe]).getByText("BOLTON CONSTRUCTION");
    // Le texte se tronque dans une grille qui ne réclame rien au minimum…
    expect(nom.className).toContain("truncate");
    expect(nom).toHaveAttribute("title", "BOLTON CONSTRUCTION");
    expect(nom.parentElement!.className).toContain("grid-cols-[minmax(0,1fr)]");
    // … sans aucune borne fixe, ni dans la cellule ni ailleurs sur la ligne.
    expect(ligne.innerHTML).not.toMatch(/max-w-\[\d+px\]/);
    // Plancher posé sur la cellule renseignée seulement : le Dirigeant à « - » n'en a pas.
    expect(cellules[COLONNE.societe].className).toContain("min-w-[80px]");
    expect(cellules[COLONNE.dirigeant].className).not.toContain("min-w-[80px]");
  });

  it("un lead personne : nom et poste dans la même grille, plancher sur la cellule", async () => {
    const ligne = await rendre([lead()], "Maxime PERRIN");
    const cellule = within(ligne).getAllByRole("cell")[COLONNE.dirigeant];
    expect(cellule.className).toContain("min-w-[80px]");
    expect(within(cellule).getByText("Président").parentElement).toBe(within(cellule).getByText("Maxime PERRIN").parentElement);
  });

  it("le commentaire d'appel ne fixe plus la largeur de sa colonne", async () => {
    const ligne = await rendre([lead({
      dernier_appel: { resultat: "messagerie", appele_le: "2026-11-10T09:00:00Z", auteur_nom: "Guy SPIER", commentaire: "Rappeler après le conseil", date_prevue: null },
    } as Partial<Lead>)], "Maxime PERRIN");
    const commentaire = within(ligne).getByText("Rappeler après le conseil");
    expect(commentaire.className).toMatch(/\bw-0 min-w-full truncate\b/);
    expect(commentaire).toHaveAttribute("title", "Rappeler après le conseil");
  });
});

describe("« Tous les leads », le conseiller en initiales", () => {
  it("les initiales des cartes du pipe, nom complet au survol, jamais le nom en toutes lettres", async () => {
    await rendre([lead()], "Maxime PERRIN");
    fireEvent.click(screen.getByRole("button", { name: "Tous les leads" }));
    // Guy SPIER et Gilles SOREL : « GSp », comme sur les cartes du pipe ; on
    // attend le référentiel, sans lequel les initiales vaudraient « GS ».
    await waitFor(() => expect(screen.getByTitle("Guy SPIER").querySelector("[aria-hidden=true]")!.textContent).toBe("GSp"));
    const pastille = screen.getByTitle("Guy SPIER");
    expect(within(pastille).getByText("Conseiller : Guy SPIER").className).toContain("sr-only");
    expect(screen.queryByText("Guy SPIER")).toBeNull();
  });

  it("l'intitulé est un pictogramme : il garde le nom « Conseiller », il ne fixe plus la colonne", async () => {
    await rendre([lead()], "Maxime PERRIN");
    fireEvent.click(screen.getByRole("button", { name: "Tous les leads" }));
    const entete = await screen.findByRole("columnheader", { name: "Conseiller" });
    const bouton = within(entete).getByRole("button", { name: "Conseiller" });
    expect(bouton).toHaveAttribute("title", "Conseiller");
    expect(within(bouton).getByText("Conseiller").className).toContain("sr-only");
    expect(bouton.querySelector("svg.lucide-user-round")).not.toBeNull();
  });

  it("« Mes leads » n'a toujours pas de colonne Conseiller", async () => {
    await rendre([lead()], "Maxime PERRIN");
    expect(screen.queryByRole("columnheader", { name: "Conseiller" })).toBeNull();
    expect(screen.queryByTitle("Guy SPIER")).toBeNull();
  });
});

describe("Un nom par chose, d'une page à l'autre", () => {
  it("« Patrimoine net », comme l'imprimé, plus « Valeur nette du patrimoine »", () => {
    render(<SynthesePatrimoine parts={[{ code: "immobilier", nom: "Immobilier", valeur: 250000 }]} valeurNette={110126} passif={139874} />);
    expect(screen.getByText("Patrimoine net")).toBeInTheDocument();
    expect(screen.queryByText(/Valeur nette/)).toBeNull();
  });

  it("« Email », comme la fiche personne : la fiche société et ses champs manquants ne disent plus « E-mail »", () => {
    expect(libelleChampBilan("email", true)).toBe("Email de la société");
  });

  it("la part de l'anneau des Objectifs se nomme comme son bloc, « Supports financiers »", () => {
    const parts = repartitionFinanciere([{ code: "investie", nom: "Supports financiers", valeur: 32000 }]);
    expect(parts.map((p) => p.nom)).toEqual(["Supports financiers"]);
  });
});
