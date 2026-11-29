/**
 * Les listes du CRM disent, ligne par ligne, si le dossier s'écrit.
 *
 * Constaté : Serge KLEIN, conseiller qui cumule la conformité, lit tout son
 * cabinet. `/moi` dit qu'il écrit (son portefeuille) ; le tiroir de lead, le
 * statut de ligne, le bouton Business et les cartes du pipe lui offraient
 * donc l'écriture sur les dossiers de ses confrères, et le serveur répondait
 * « Lead introuvable. ». Chaque ligne porte désormais `peut_ecrire`, calculé
 * par la garde du serveur ; l'écran le lit avant `/moi`.
 *
 * Roster fictif fermé : Daniel LEMAIRE et David ESTRADE (dossiers d'une
 * consoeur), Aswath DAMODARAN et Hector MASSON (les siens).
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { Lead, Prospect } from "@/lib/api-types";

const potentielVide = { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 };

function lead(id: string, prenom: string, nom: string, peut_ecrire: boolean): Lead {
  return {
    id, civilite: "M.", nom, prenom, date_naissance: null, telephone: "06 11 22 33 44",
    email: null, origine: "cold_call", statut_lead: "a_rappeler", archive: false,
    conseiller_id: null, conseiller_nom: null, titre_poste: null, entreprise: null,
    linkedin_url: null, photo_url: null, import_lot_id: null, date_relance: null,
    statut_lead_depuis: null, created_at: "2026-10-20T09:00:00Z",
    updated_at: "2026-10-20T09:00:00Z",
    peut_ecrire,
  };
}

function prospect(id: string, prenom: string, nom: string, peut_ecrire: boolean): Prospect {
  return {
    id, civilite: "M.", nom, prenom, telephone: null, email: null,
    conseiller_id: null, conseiller_nom: null, etape: "r0", date_prochain_rdv: null,
    heure_prochain_rdv: null, potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 }, opportunite_id: `o-${id}`,
    statut_opportunite: "en_cours", date_relance: null,
    profil: { objectifs: [] }, photo_url: null, rdv_manque: false,
    issue_perte: null, commentaire_perte: null, derogation_conformite: false,
    created_at: "2026-10-20T09:00:00Z", updated_at: "2026-10-20T09:00:00Z", peut_ecrire,
  };
}

const LEADS = [lead("l-lemaire", "Daniel", "LEMAIRE", false), lead("l-damo", "Aswath", "DAMODARAN", true)];
const PROSPECTS = [
  prospect("p-estrade", "David", "ESTRADE", false),
  prospect("p-masson", "Hector", "MASSON", true),
];

vi.mock("@/lib/api-conformite", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-conformite")>()),
  rappelsMailConformite: async () => ({ lignes: {} }),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  const pagine = <T,>(elements: T[]) => ({ elements, total: elements.length, page: 1, par_page: 25 });
  return {
    ...original,
    moi: async () => ({
      id: "u-serge", email: "serge@test.local", nom: "KLEIN", prenom: "Serge",
      role_global: null, ecrit_les_dossiers: true,
      borne_au_portefeuille: false,
    }),
    referentielConseillers: async () => ({ elements: [] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerInteractions: async () => ({ elements: [] }),
    listerAppelsLead: async () => [],
    listerLeads: async () => pagine(LEADS),
    listerProspects: async () => pagine(PROSPECTS),
    statsProspection: async () => ({
      leads: 0, appeles: 0, decroches: 0, taux_decroche_pct: 0,
      rdv_pris: 0, taux_rdv_pct: 0, nb_actifs: 0, nb_archives: 0,
    }),
    kanban: async () => ({
      etapes: (["r_moins_1", "r0", "r1", "r2", "r_sign"] as const).map((etape) => ({
        etape, cartes: etape === "r1" ? PROSPECTS : [], totaux: potentielVide,
      })),
      totaux: { ...potentielVide, nb_contrats: 0, nb_prospects: 2 },
    }),
    listerClients: async () => pagine([]),
    statsClients: async () => ({ ...potentielVide, ca_estime: null, nb_clients: 0 }),
    listerAffaires: async () => pagine([]),
    statsAffaires: async () => ({ ...potentielVide, ca_estime: null, nb_affaires: 0 }),
    listerAffairesEnCours: async () => ({ elements: [], total: 0 }),
  };
});

import CRM from "@/pages/CRM";
import { LeadDetailDrawer } from "@/components/crm/LeadDetailDrawer";
import { cleMoi } from "@/hooks/useMoi";

function avecRequetes(ui: React.ReactElement, entree = "/crm") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(cleMoi(), {
    id: "u-serge", email: "serge@test.local", nom: "KLEIN", prenom: "Serge",
    role_global: null, ecrit_les_dossiers: true,
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entree]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("le geste de ligne suit le dossier, pas /moi", () => {
  it("leads : statut de ligne figé sur le lead d'une consoeur, libre sur le sien", async () => {
    avecRequetes(<CRM />, "/crm?tab=leads");
    // La pastille du lead d'une consoeur ne s'ouvre pas (plus de bouton),
    // celle du sien oui.
    const damodaran = await screen.findByRole("button", { name: /^Statut de Aswath DAMODARAN/ });
    expect(damodaran).toBeEnabled();
    expect(screen.queryByRole("button", { name: /^Statut de Daniel LEMAIRE/ })).toBeNull();
    // Le geste de bout de ligne (relance) n'est offert que sur le sien.
    const ligneLoeb = screen.getByText(/LEMAIRE/).closest("tr") as HTMLElement;
    expect(within(ligneLoeb).queryByRole("button", { name: /Programmer une date/ })).toBeNull();
  });

  it("prospects : « Avancer » absent sur le dossier d'une consoeur", async () => {
    avecRequetes(<CRM />, "/crm?tab=prospects");
    const masson = await screen.findByText("Hector MASSON");
    const ligneMarks = masson.closest("tr") as HTMLElement;
    expect(within(ligneMarks).getByRole("button", { name: /Avancer/ })).toBeInTheDocument();
    const ligneEinhorn = screen.getByText("David ESTRADE").closest("tr") as HTMLElement;
    expect(within(ligneEinhorn).queryByRole("button", { name: /Avancer/ })).toBeNull();
  });

  it("tiroir du lead d'une consoeur : ni Enregistrer ni Supprimer, champs figés", async () => {
    avecRequetes(<LeadDetailDrawer lead={LEADS[0]} open onOpenChange={() => {}} />);
    await waitFor(() => expect(screen.getByDisplayValue("Daniel")).toBeDisabled());
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Supprimer le lead" })).toBeNull();
  });

  it("tiroir de son lead : l'écriture reste offerte", async () => {
    avecRequetes(<LeadDetailDrawer lead={LEADS[1]} open onOpenChange={() => {}} />);
    expect(await screen.findByRole("button", { name: "Supprimer le lead" })).toBeInTheDocument();
    expect(screen.getByDisplayValue("Aswath")).toBeEnabled();
  });
});
