/**
 * Onglet Leads aligné sur un fichier de phoning : colonne Lead,
 * pastille de statut et son menu d'appel, journal, blocage, prochaine action.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Lead } from "@/lib/api-types";

const listerLeads = vi.fn();
const moi = vi.fn();
const enregistrerAppelLead = vi.fn();
const annulerDernierAppelLead = vi.fn();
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
    listerLeads: (params: unknown) => listerLeads(params),
    moi: () => moi(),
    enregistrerAppelLead: (id: string, corps: unknown) => enregistrerAppelLead(id, corps),
    annulerDernierAppelLead: (id: string) => annulerDernierAppelLead(id),
  };
});

/* Le bloc mail de la planification a ses propres tests (il lit les modèles
   de mail au serveur). */
vi.mock("@/components/crm/PreparerMailRdv", () => ({ PreparerMailRdv: () => null }));

import CRM from "@/pages/CRM";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Perrin", prenom: "Maxime",
    date_naissance: null, telephone: "06 10 20 30 40", email: "m.perrin@exemple.fr",
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: "Président", entreprise: "Perrin Holding", linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    entreprise_ville: "Strasbourg",
    dernier_appel: null, bloque_jusqu_au: null, opposition: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  } as Lead;
}

function appel(surcharges: Partial<NonNullable<Lead["dernier_appel"]>> = {}) {
  return {
    resultat: "messagerie" as const, appele_le: "2026-11-10T09:00:00Z",
    auteur_nom: "Guy SPIER", commentaire: null, date_prevue: null,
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

async function ligneDuLead(leads: Lead[] = [lead()]) {
  listerLeads.mockResolvedValue({ elements: leads, total: leads.length, page: 1, par_page: 25 });
  renderCRM();
  return (await screen.findByText(/PERRIN/)).closest("tr") as HTMLElement;
}

async function ouvrirMenu(leads?: Lead[]) {
  const ligne = await ligneDuLead(leads);
  fireEvent.click(within(ligne).getByRole("button", { name: /^Statut de Maxime PERRIN/ }));
  await screen.findByText("A décroché");
  return ligne;
}

beforeEach(() => {
  vi.clearAllMocks();
  moi.mockResolvedValue({ borne_au_portefeuille: false });
  enregistrerAppelLead.mockResolvedValue(lead());
  annulerDernierAppelLead.mockResolvedValue(lead());
});

describe("tableau des leads : colonne Lead", () => {
  it("n'a plus de colonne Email, et réunit Prénom NOM et le poste dans une cellule", async () => {
    const ligne = await ligneDuLead();
    expect(screen.queryByRole("columnheader", { name: /Email/ })).toBeNull();
    expect(screen.getByRole("columnheader", { name: /^Dirigeant/ })).toBeInTheDocument();
    const cellule = screen.getByText("Maxime PERRIN").closest("td") as HTMLElement;
    expect(cellule).toHaveTextContent("Président");
    expect(within(ligne).queryByText("m.perrin@exemple.fr")).toBeNull();
  });

  /* Conseiller seulement sur « Tous les leads » :
     sur « Mes leads », la vue par défaut, chaque ligne redirait le connecté
     (`listes-homogenes.test.tsx`). */
  it("les colonnes du fichier de phoning, dans son ordre", async () => {
    const ligne = await ligneDuLead([lead({
      entreprise_ca: 4_200_000, entreprise_resultat: 310_000, rdv_pris_le: "2026-11-12T14:30:00Z",
    })]);
    const entetes = screen.getAllByRole("columnheader").map((th) => th.textContent?.trim());
    expect(entetes.filter((t) => t && t !== "")).toEqual(expect.arrayContaining([
      "Dirigeant", "Téléphone", "Holding / Société", "CA", "Résultat",
      "Statut", "Dernière action", "Pris le", "Prochaine action",
    ]));
    const ordre = ["Dirigeant", "Téléphone", "Holding / Société", "CA", "Résultat", "Statut", "Dernière action", "Pris le", "Prochaine action"]
      .map((t) => entetes.findIndex((e) => e?.startsWith(t)));
    expect([...ordre].sort((a, b) => a - b)).toEqual(ordre);
    expect(within(ligne).getByText("4,2 M€")).toBeInTheDocument();
    expect(within(ligne).getByText("310 k€")).toBeInTheDocument();
    expect(within(ligne).getByText(/12\/11\/2026/)).toBeInTheDocument();
  });

  it("la colonne Entreprise porte la ville dessous", async () => {
    const ligne = await ligneDuLead();
    const cellule = within(ligne).getByText("Perrin Holding").closest("td") as HTMLElement;
    expect(cellule).toHaveTextContent("Strasbourg");
  });
});

describe("menu de la pastille", () => {
  it("liste les deux groupes et les huit résultats", async () => {
    await ouvrirMenu();
    expect(screen.getByText("A décroché")).toBeInTheDocument();
    expect(screen.getByText("N'a pas décroché")).toBeInTheDocument();
    for (const libelle of [
      "RDV pris", "À relancer", "Pas intéressé", "Hors cible", "Opposition",
      "Pas de réponse", "Messagerie", "Faux numéro",
    ]) {
      expect(screen.getByRole("button", { name: libelle })).toBeInTheDocument();
    }
  });

  it("« Pas de réponse » s'enregistre d'un clic, sans formulaire", async () => {
    await ouvrirMenu();
    fireEvent.click(screen.getByRole("button", { name: "Pas de réponse" }));
    await waitFor(() =>
      expect(enregistrerAppelLead).toHaveBeenCalledWith("l1", { resultat: "pas_de_reponse" }),
    );
    expect(screen.queryByTestId("formulaire-appel")).toBeNull();
  });

  it("« À relancer » ouvre le formulaire : Enregistrer reste éteint sans commentaire, la date part en ISO", async () => {
    await ouvrirMenu();
    fireEvent.click(screen.getByRole("button", { name: "À relancer" }));
    const enregistrer = await screen.findByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toBeDisabled();

    // Le jour au champ de date de l'outil, l'heure (10 h par défaut) à côté.
    fireEvent.change(screen.getByLabelText("Date prévue"), { target: { value: "04/03/2099" } });
    fireEvent.change(screen.getByLabelText("Commentaire"), { target: { value: "Après la clôture" } });
    expect(enregistrer).toBeEnabled();
    fireEvent.click(enregistrer);

    await waitFor(() => expect(enregistrerAppelLead).toHaveBeenCalledTimes(1));
    const [id, corps] = enregistrerAppelLead.mock.calls[0];
    expect(id).toBe("l1");
    expect(corps.resultat).toBe("a_relancer");
    expect(corps.commentaire).toBe("Après la clôture");
    // 10h00 à Paris le 4 mars 2099 (hiver, UTC+1).
    expect(corps.date_prevue).toBe("2099-03-04T09:00:00.000Z");
  });

  /* « RDV pris » ouvre la planification du kanban
     (semaine du conseiller, heure, mail), plus un champ date nu. Le détail
     (promotion au R-1, aucun second appel) est dans
     statut-lead-rdv-pris.test.tsx. */
  it("« RDV pris » ouvre la planification au R-1, plus le formulaire d'appel", async () => {
    await ouvrirMenu();
    fireEvent.click(screen.getByRole("button", { name: "RDV pris" }));
    const dialogue = await screen.findByRole("dialog", { name: /Planifier le RDV/ });
    expect(within(dialogue).getByRole("button", { name: /Choisir une date/ })).toBeInTheDocument();
    expect(within(dialogue).getByText(/R-1 · Présentation du cabinet/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Date prévue")).toBeNull();
    expect(screen.queryByTestId("formulaire-appel")).toBeNull();
  });

  it("n'a pas de case « Information RGPD donnée »", async () => {
    await ouvrirMenu();
    fireEvent.click(screen.getByRole("button", { name: "À relancer" }));
    await screen.findByTestId("formulaire-appel");
    expect(screen.queryByText(/RGPD/)).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("« Annuler la dernière action » est absent sans appel", async () => {
    await ouvrirMenu([lead({ dernier_appel: null })]);
    expect(screen.queryByRole("button", { name: /Annuler la dernière action/ })).toBeNull();
  });

  it("« Annuler la dernière action » appelle l'annulation quand il y a un appel", async () => {
    await ouvrirMenu([lead({ statut_lead: "injoignable", dernier_appel: appel() })]);
    fireEvent.click(screen.getByRole("button", { name: /Annuler la dernière action/ }));
    await waitFor(() => expect(annulerDernierAppelLead).toHaveBeenCalledWith("l1"));
  });
});

describe("lead bloqué", () => {
  // La date sous la pastille, année comprise.
  it("pas intéressé récent : « Bloqué », « Rappel le 19/12/2026 », sans bouton", async () => {
    const ligne = await ligneDuLead([
      lead({ statut_lead: "pas_interesse", bloque_jusqu_au: "2026-12-19", dernier_appel: appel({ resultat: "pas_interesse" }) }),
    ]);
    expect(within(ligne).getByText("Bloqué")).toBeInTheDocument();
    expect(within(ligne).getByText("Rappel le 19/12/2026")).toBeInTheDocument();
    expect(within(ligne).queryByRole("button", { name: /^Statut de/ })).toBeNull();
  });

  it("opposition : pastille non cliquable", async () => {
    const ligne = await ligneDuLead([lead({ statut_lead: "opposition", opposition: true })]);
    expect(within(ligne).getByText("Opposition")).toBeInTheDocument();
    expect(within(ligne).queryByRole("button", { name: /^Statut de/ })).toBeNull();
  });
});

describe("dernière et prochaine action", () => {
  it("la dernière action dit le résultat, l'auteur et le commentaire", async () => {
    const ligne = await ligneDuLead([
      lead({ statut_lead: "pas_interesse", dernier_appel: appel({ resultat: "pas_interesse", commentaire: "A déjà un conseiller" }) }),
    ]);
    expect(within(ligne).getByText(/Guy SPIER/)).toBeInTheDocument();
    expect(within(ligne).getByText("A déjà un conseiller")).toBeInTheDocument();
  });

  it("une relance dont la date prévue est passée se lit « Relance - en retard »", async () => {
    const ligne = await ligneDuLead([
      lead({
        statut_lead: "a_rappeler",
        dernier_appel: appel({ resultat: "a_relancer", date_prevue: "2020-01-02T09:00:00Z", commentaire: "Rappeler" }),
      }),
    ]);
    const bouton = within(ligne).getByRole("button", { name: /Relance - en retard/ });
    expect(bouton.className).toContain("text-destructive");
  });

  it("une relance à venir ne dit pas « en retard »", async () => {
    const ligne = await ligneDuLead([
      lead({
        statut_lead: "a_rappeler",
        dernier_appel: appel({ resultat: "a_relancer", date_prevue: "2099-01-02T09:00:00Z" }),
      }),
    ]);
    expect(within(ligne).queryByText(/en retard/)).toBeNull();
    expect(within(ligne).getByRole("button", { name: /^Relance/ })).toBeInTheDocument();
  });

  it("RDV pris garde « Planifier RDV » et montre la date prévue dessous", async () => {
    const ligne = await ligneDuLead([
      lead({
        statut_lead: "rdv_pris",
        dernier_appel: appel({ resultat: "rdv", date_prevue: "2099-01-02T09:00:00Z" }),
      }),
    ]);
    expect(within(ligne).getByRole("button", { name: /Planifier RDV/ })).toBeInTheDocument();
    expect(within(ligne).getByText(/02\/01\/2099/)).toBeInTheDocument();
  });
});

describe("fix round 1 : lecture seule, RDV en retard, filtre, résultat inconnu", () => {
  it("ligne en lecture seule : la relance échue se lit, sans bouton", async () => {
    const ligne = await ligneDuLead([
      lead({
        statut_lead: "a_rappeler", peut_ecrire: false,
        dernier_appel: appel({ resultat: "a_relancer", date_prevue: "2020-01-02T09:00:00Z" }),
      }),
    ]);
    const texte = within(ligne).getByText(/Relance - en retard/);
    expect(texte.className).toContain("text-destructive");
    expect(within(ligne).queryByRole("button", { name: /Relance/ })).toBeNull();
  });

  it("RDV passé : « RDV - en retard » en rouge, avec le geste Planifier RDV", async () => {
    const ligne = await ligneDuLead([
      lead({
        statut_lead: "rdv_pris",
        dernier_appel: appel({ resultat: "rdv", date_prevue: "2020-01-02T09:00:00Z" }),
      }),
    ]);
    expect(within(ligne).getByText(/RDV - en retard/).className).toContain("text-destructive");
    expect(within(ligne).getByRole("button", { name: /Planifier RDV/ })).toBeInTheDocument();
  });

  it("RDV à venir : « RDV » et la date, sans retard", async () => {
    const ligne = await ligneDuLead([
      lead({
        statut_lead: "rdv_pris",
        dernier_appel: appel({ resultat: "rdv", date_prevue: "2099-01-02T09:00:00Z" }),
      }),
    ]);
    expect(within(ligne).queryByText(/en retard/)).toBeNull();
    expect(within(ligne).getByText("RDV")).toBeInTheDocument();
  });

  it("la colonne Dernière action n'est pas triable", async () => {
    await ligneDuLead();
    expect(screen.queryByRole("button", { name: /Dernière action/ })).toBeNull();
  });

  /* « Filtrer » par statut remplacé par la bascule « Mes leads / Pot
     commun ». */
  it("la bascule interroge « Mes leads » puis le pot commun, sur les actifs", async () => {
    await ligneDuLead();
    expect(screen.queryByRole("button", { name: /Filtrer/ })).toBeNull();
    expect(listerLeads).toHaveBeenLastCalledWith(
      expect.objectContaining({ vue: "mes_leads", archive: false }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Pot commun" }));
    await waitFor(() =>
      expect(listerLeads).toHaveBeenLastCalledWith(
        expect.objectContaining({ vue: "pot_commun", archive: false }),
      ),
    );
  });

  it("un code de résultat inconnu s'affiche tel quel", async () => {
    const { resultatAppel } = await import("@/lib/statuts-lead");
    expect(resultatAppel("nouveau_code" as never).libelle).toBe("nouveau_code");
  });
});
