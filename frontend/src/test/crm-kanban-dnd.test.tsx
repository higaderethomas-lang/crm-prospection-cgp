/**
 * Glisser-déposer une carte entre colonnes du pipe.
 * Le drop n'applique rien directement : il ouvre MoveStepModal préremplie
 * (étape source vers étape cible), la même modale que les boutons
 * Avancer/Reculer. Seules les paires adjacentes sont des cibles valides
 * (le serveur n'accepte que +1/-1) ; les boutons restent
 * (accessibilité), le DnD s'ajoute.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import CRM from "@/pages/CRM";
import { ProspectCard } from "@/components/crm/ProspectCard";
import { etapeAdjacente } from "@/lib/pipe";
import type { Prospect } from "@/lib/api-types";

// `vi.mock` est hissé en tête de fichier par vitest, quel que soit l'endroit
// où il est écrit : la variable capturée par sa fabrique doit donc, elle
// aussi, vivre au niveau module (pas dans un describe), sous peine d'erreur
// de hissage ("kanbanMock is not defined").
const kanbanMock = vi.fn();


vi.mock("@/lib/api-conformite", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-conformite")>()),
  // Les rappels de conformité viennent du serveur : doublés
  // vides pour la garde fetch, le repli local sert.
  rappelsMailConformite: async () => ({ lignes: {} }),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  // La page CRM monte ses onglets d'un coup : chacun demande sa liste,
  // ses compteurs et les référentiels du filtre. Seul le kanban est jugé ici,
  // le reste partait sur le réseau. Doublés vides, les autres onglets rendent
  // leur état vide et le pipe garde la scène.
  const pagineVide = { elements: [], total: 0, page: 1, par_page: 25 };
  const potentielVide = {
    montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0,
  };
  return {
    ...original,
    moi: async () => ({
      id: "u1", email: "dev@exemple.fr", nom: "Dev", prenom: "Compte",
      role_global: null, fullenrich_configure: false,
    }),
    referentielConseillers: async () => ({ elements: [] }),
    referentielAssureurs: async () => ({ elements: [] }),
    referentielCabinets: async () => ({ elements: [] }),
    referentielReseaux: async () => ({ elements: [] }),
    listerLeads: async () => pagineVide,
    listerProspects: async () => pagineVide,
    statsProspection: async () => ({
      leads: 0, appeles: 0, decroches: 0, taux_decroche_pct: 0,
      rdv_pris: 0, taux_rdv_pct: 0, nb_actifs: 0, nb_archives: 0,
    }),
    listerClients: async () => pagineVide,
    statsClients: async () => ({ ...potentielVide, ca_estime: null, nb_clients: 0 }),
    kanban: () => kanbanMock(),
    // La modale d'avancement lit les business potentiels de la fiche :
    // une fiche sans ligne.
    listerPotentiels: async () => ({ elements: [] }),
  };
});

// La modale d'avancée porte un bloc mail, qui lit la signature et les modèles
// du CGP. Le drop est ce qui se juge ici, pas le mail : réglages vides.
vi.mock("@/lib/api-reglages", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-reglages")>()),
  lireReglagesMailsRdv: async () => ({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  }),
}));

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function prospect(surcharges: Partial<Prospect> = {}): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Petit", prenom: "Vincent",
    telephone: "06 11 22 33 44", email: null, conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: null, heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null, profil: { objectifs: [] }, photo_url: null,
    rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

describe("etapeAdjacente", () => {
  it("r0 -> r1 est un avancement", () => {
    expect(etapeAdjacente("r0", "r1")).toBe("forward");
  });
  it("r1 -> r0 est un recul", () => {
    expect(etapeAdjacente("r1", "r0")).toBe("backward");
  });
  it("r_moins_1 -> r2 n'est pas une cible valide (saut de deux étapes)", () => {
    expect(etapeAdjacente("r_moins_1", "r2")).toBeNull();
  });
  it("une étape vers elle-même n'est pas une cible valide", () => {
    expect(etapeAdjacente("r1", "r1")).toBeNull();
  });
});

describe("ProspectCard, glisser-déposer", () => {
  it("est déplaçable et signale le début du glissement quand onCardDragStart est fourni", () => {
    const onCardDragStart = vi.fn();
    renderAvecQuery(<ProspectCard prospect={prospect()} etape="r1" onCardDragStart={onCardDragStart} />);
    const carte = screen.getByText("Vincent PETIT").closest("[draggable]") as HTMLElement;
    expect(carte).toHaveAttribute("draggable", "true");
    fireEvent.dragStart(carte, { dataTransfer: { effectAllowed: "" } });
    expect(onCardDragStart).toHaveBeenCalledWith("p1");
  });

  it("n'est pas déplaçable sans onCardDragStart", () => {
    renderAvecQuery(<ProspectCard prospect={prospect()} etape="r1" />);
    const carte = screen.getByText("Vincent PETIT").closest("[draggable]") as HTMLElement;
    expect(carte).toHaveAttribute("draggable", "false");
  });

  it("signale la fin du glissement", () => {
    const onCardDragEnd = vi.fn();
    renderAvecQuery(
      <ProspectCard prospect={prospect()} etape="r1" onCardDragStart={() => {}} onCardDragEnd={onCardDragEnd} />,
    );
    fireEvent.dragEnd(screen.getByRole("button", { name: /Vincent PETIT/ }));
    expect(onCardDragEnd).toHaveBeenCalled();
  });
});

describe("CRM, glisser-déposer une carte du pipe", () => {
  function potentielVide() {
    return { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 };
  }

  function kanbanReponse() {
    const etapes = ["r_moins_1", "r0", "r1", "r2", "r_sign"] as const;
    return {
      etapes: etapes.map((etape) => ({
        etape,
        cartes: etape === "r_moins_1" ? [{
          id: "p1", civilite: "M.", nom: "Petit", prenom: "Vincent",
          telephone: null, email: null, conseiller_id: null, conseiller_nom: null,
          etape: "r_moins_1", date_prochain_rdv: null, heure_prochain_rdv: null, potentiel: potentielVide(),
          opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null, profil: { objectifs: [] },
          photo_url: null, rdv_manque: false,
          issue_perte: null, commentaire_perte: null,
          derogation_conformite: false,
          created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
        }] : [],
        totaux: potentielVide(),
      })),
      totaux: { ...potentielVide(), nb_contrats: 0, nb_prospects: 1 },
    };
  }

  function renderCRMSurPipe() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/crm?tab=pipe"]}>
          <CRM />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  it("un drop sur la colonne adjacente ouvre la modale préremplie", async () => {
    kanbanMock.mockResolvedValue(kanbanReponse());
    renderCRMSurPipe();
    const carte = await screen.findByRole("button", { name: /Vincent PETIT/ });
    const colonneCible = screen.getByTestId("colonne-r0");

    fireEvent.dragStart(carte, { dataTransfer: { effectAllowed: "" } });
    fireEvent.drop(colonneCible, { dataTransfer: {} });

    expect(await screen.findByText("Avancer le prospect")).toBeInTheDocument();
  });

  it("un drop sur une colonne non adjacente n'ouvre aucune modale", async () => {
    kanbanMock.mockResolvedValue(kanbanReponse());
    renderCRMSurPipe();
    const carte = await screen.findByRole("button", { name: /Vincent PETIT/ });
    const colonneCible = screen.getByTestId("colonne-r1");

    fireEvent.dragStart(carte, { dataTransfer: { effectAllowed: "" } });
    fireEvent.drop(colonneCible, { dataTransfer: {} });

    expect(screen.queryByText("Avancer le prospect")).not.toBeInTheDocument();
    expect(screen.queryByText("Reculer le prospect")).not.toBeInTheDocument();
  });
});
