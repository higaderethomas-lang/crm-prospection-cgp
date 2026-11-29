/**
 * Homogénéité des listes. Gardes : le nom du foyer est celui de la fiche, la densité des
 * lignes est commune, le tableau Leads ne porte pas de colonne constante, les
 * dates et les montants des listes ont un seul format, un lead société se lit
 * dans la colonne Société.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Lead, Prospect } from "@/lib/api-types";
import { libelleFoyer, nomDeLigne } from "@/lib/noms";
import { libelleFoyer as libelleFoyerDeLaFiche } from "@/pages/FicheClient";
import { montantCompact } from "@/lib/formats";
import { LIGNE_DE_LISTE } from "@/lib/densite-listes";

const listerLeads = vi.fn();
const listerProspects = vi.fn();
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
    listerProspects: (params: unknown) => listerProspects(params),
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
  };
});
vi.mock("@/components/crm/PreparerMailRdv", () => ({ PreparerMailRdv: () => null }));

import CRM from "@/pages/CRM";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "PERRIN", prenom: "Maxime",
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

function prospect(surcharges: Partial<Prospect> = {}): Prospect {
  return {
    id: "p1", nature: "physique", civilite: null, nom: "WEBER", prenom: "Gisèle",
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

function renderCRM(onglet = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/crm${onglet}`]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function ligneDuLead(leads: Lead[], texte: RegExp | string = /PERRIN/) {
  listerLeads.mockResolvedValue({ elements: leads, total: leads.length, page: 1, par_page: 25 });
  renderCRM();
  return (await screen.findByText(texte)).closest("tr") as HTMLElement;
}

beforeEach(() => {
  vi.clearAllMocks();
  moi.mockResolvedValue({ borne_au_portefeuille: false });
  listerProspects.mockResolvedValue({ elements: [], total: 0, page: 1, par_page: 25 });
});

describe("le foyer se nomme comme sur sa fiche", () => {
  it("une seule fonction : celle de la fiche est celle des listes", () => {
    expect(libelleFoyerDeLaFiche).toBe(libelleFoyer);
  });

  it("nomDeLigne : le foyer, la société, la personne seule", () => {
    const membres = [{ prenom: "gisèle", nom: "weber" }, { prenom: "Pierre", nom: "WEBER" }];
    expect(nomDeLigne({ prenom: "Gisèle", nom: "WEBER", membres_foyer: membres })).toBe("Gisèle et Pierre WEBER");
    expect(nomDeLigne({ prenom: "Paul", nom: "LEFORT", membres_foyer: [] })).toBe("Paul LEFORT");
    expect(nomDeLigne({ nature: "morale", prenom: null, nom: "Bolton" })).toBe("BOLTON");
  });

  it("la liste Prospects dit « Gisèle et Pierre WEBER », pas « Gisèle WEBER »", async () => {
    listerProspects.mockResolvedValue({
      elements: [prospect({ membres_foyer: [{ prenom: "Gisèle", nom: "WEBER" }, { prenom: "Pierre", nom: "WEBER" }] })],
      total: 1, page: 1, par_page: 25,
    });
    renderCRM("?tab=prospects");
    expect(await screen.findByText("Gisèle et Pierre WEBER")).toBeInTheDocument();
    expect(screen.queryByText("Gisèle WEBER")).toBeNull();
  });
});

describe("une densité de ligne commune", () => {
  it("la règle : 64 px de ligne, 10 px de marge verticale", () => {
    expect(LIGNE_DE_LISTE).toBe("h-16 [&>td]:py-2.5");
  });

  it("les lignes des Leads la portent", async () => {
    const ligneLead = await ligneDuLead([lead()]);
    expect(ligneLead.className).toContain("h-16");
    expect(ligneLead.className).toContain("[&>td]:py-2.5");
  });

  it("les lignes des Prospects la portent, et la gouttière est celle du Portefeuille", async () => {
    listerProspects.mockResolvedValue({ elements: [prospect()], total: 1, page: 1, par_page: 25 });
    renderCRM("?tab=prospects");
    const ligne = (await screen.findByText("Gisèle WEBER")).closest("tr") as HTMLElement;
    expect(ligne.className).toContain("h-16");
    expect(ligne.closest("table")?.className).toContain("[&>*>tr>*]:px-3");
  });
});

describe("le tableau Leads tient dans sa carte", () => {
  it("« Mes leads » : pas de colonne Conseiller, chaque ligne y redisait le connecté", async () => {
    await ligneDuLead([lead()]);
    expect(screen.queryByRole("columnheader", { name: /^Conseiller/ })).toBeNull();
    expect(screen.queryByText("Guy SPIER")).toBeNull();
  });

  it("« Tous les leads » : la colonne Conseiller revient, en initiales", async () => {
    await ligneDuLead([lead()]);
    fireEvent.click(screen.getByRole("button", { name: "Tous les leads" }));
    expect(await screen.findByRole("columnheader", { name: /^Conseiller/ })).toBeInTheDocument();
    const pastille = await screen.findByTitle("Guy SPIER");
    expect(pastille.querySelector("[aria-hidden=true]")!.textContent).toBe("GS");
  });

  it("« Pris le » : la date puis l'heure, l'intitulé sur une ligne", async () => {
    const ligne = await ligneDuLead([lead({ rdv_pris_le: "2026-11-12T13:30:00Z" })]);
    expect(within(ligne).getByText("12/11/2026")).toBeInTheDocument();
    expect(within(ligne).getByText("14h30")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Pris le" }).className).toContain("whitespace-nowrap");
  });

  it("les valeurs longues sont bornées et gardent leur texte en infobulle", async () => {
    const longue = "Perrin Investment Funds Participations";
    const ligne = await ligneDuLead([lead({ entreprise: longue })]);
    const societe = within(ligne).getByText(longue);
    expect(societe.className).toContain("truncate");
    // Plus de borne fixe à 80 px, une grille qui cède.
    expect(societe.parentElement!.className).toContain("grid-cols-[minmax(0,1fr)]");
    expect(societe).toHaveAttribute("title", longue);
    // Plus aucun palier à 1 280 px de cadre, qui faisait déborder jusqu'à 1 480.
    expect(ligne.innerHTML).not.toContain("min-width:1280px");
  });

  it("lead bloqué : la pastille dit « Bloqué », la date du rappel en dessous, année comprise", async () => {
    const ligne = await ligneDuLead([lead({ statut_lead: "pas_interesse", bloque_jusqu_au: "2027-01-23" })]);
    expect(within(ligne).getByText("Bloqué")).toBeInTheDocument();
    expect(within(ligne).getByText("Rappel le 23/01/2027")).toBeInTheDocument();
    expect(within(ligne).queryByText(/Bloqué · rappel/)).toBeNull();
  });
});

describe("mêmes noms, mêmes formats", () => {
  it("le titre de la page est le nom du menu", async () => {
    await ligneDuLead([lead()]);
    expect(screen.getByRole("heading", { level: 1, name: "CRM & prospection" })).toBeInTheDocument();
    expect(screen.queryByText("CRM / prospection")).toBeNull();
  });

  it("une relance sans heure s'écrit JJ/MM/AAAA", async () => {
    const ligne = await ligneDuLead([lead({ statut_lead: "a_rappeler", date_relance: "2099-03-04" })]);
    expect(within(ligne).getByRole("button", { name: /Relance 04\/03\/2099/ })).toBeInTheDocument();
  });
});

describe("montants compacts à la convention du produit", () => {
  it("espace fine insécable avant l'unité, « k » minuscule", () => {
    expect(montantCompact(19_800_000)).toBe("19,8\u00A0M€");
    expect(montantCompact(180_000)).toBe("180\u00A0k€");
    expect(montantCompact(450)).toBe("450\u00A0€");
    expect(montantCompact(-2_500_000)).toBe("-2,5\u00A0M€");
    expect(montantCompact(128_410_000_000)).toBe("128,4\u00A0Md€");
  });

  it("le CA d'un lead dans la liste", async () => {
    const ligne = await ligneDuLead([lead({ entreprise_ca: 4_200_000, entreprise_resultat: 310_000 })]);
    // L'espace insécable est dans le DOM ; Testing Library la normalise en
    // espace simple pour chercher, d'où le textContent en plus.
    expect(within(ligne).getByText(/^4,2\sM€$/).textContent).toBe("4,2\u00A0M€");
    expect(within(ligne).getByText(/^310\sk€$/).textContent).toBe("310\u00A0k€");
  });
});

describe("un lead société se lit dans la colonne Société", () => {
  it("la raison sociale sous « Holding / Société », un tiret sous « Dirigeant »", async () => {
    const ligne = await ligneDuLead(
      [lead({ nature: "morale", nom: "Bolton", prenom: null, titre_poste: null, entreprise: null })],
      "BOLTON",
    );
    const entetes = screen.getAllByRole("columnheader").map((th) => th.textContent?.trim() ?? "");
    const colonne = (debut: string) => entetes.findIndex((t) => t.startsWith(debut));
    const cellules = within(ligne).getAllByRole("cell");
    await waitFor(() => expect(cellules[colonne("Holding / Société")]).toHaveTextContent("BOLTON"));
    expect(cellules[colonne("Dirigeant")]).toHaveTextContent(/^-$/);
  });
});
