/**
 * La bascule vers l'autre fiche du foyer, en tête de fiche.
 *
 * Deux fiches, jamais une fusion, mais on passe de l'une à l'autre
 * facilement. Ce que ces tests tiennent : le bandeau mène à la fiche du conjoint, il est muet sans foyer (un
 * célibataire ne porte pas un bandeau vide), et un membre encore lead ne
 * reçoit pas un lien vers une fiche qui n'existe pas.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { BasculeFoyerEntete } from "@/components/crm/BasculeFoyerEntete";
import * as apiBase from "@/lib/api-base-client";

const MOI = "p1";

function rendre(section?: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <BasculeFoyerEntete personneId={MOI} section={section} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("BasculeFoyerEntete", () => {
  it("mène à la fiche du conjoint", async () => {
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" }],
    });
    rendre();
    const lien = await screen.findByRole("link", { name: "Julien MERCIER" });
    expect(lien).toHaveAttribute("href", "/prospect/p2/fiche");
  });

  it("ouvre la fiche du conjoint SUR LA SECTION où l'on est", async () => {
    /* Depuis État civil & Famille de l'un, la bascule vers l'autre reste sur
       État civil & Famille, et non sur Rendez-vous. On remplit une section pour les deux membres d'affilée, pas une fiche
       entière puis l'autre. */
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p2", prenom: "Julien", nom: "MERCIER", statut: "client" }],
    });
    rendre("bilan-etat-civil");
    const lien = await screen.findByRole("link", { name: "Julien MERCIER" });
    expect(lien).toHaveAttribute("href", "/prospect/p2/fiche#bilan-etat-civil");
  });

  it("ouvre la fiche d'un lead, et lui accroche la section courante", async () => {
    /** TEST RETOURNÉ : un foyer créé avec un lead, le bouton du conjoint
     *  ramenait sur l'onglet CRM comme si la fiche n'existait pas. Il tenait
     *  l'inverse, au motif qu'un lead
     *  se lit en modale et n'a pas de fiche. Mais un FOYER est un ménage,
     *  pas une étape de pipe : dès qu'un lead en est membre, le bilan lui
     *  est commun et sa fiche doit s'ouvrir, sur la même section. */
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p3", prenom: "Camille", nom: "ROUX", statut: "lead" }],
    });
    rendre("bilan-revenus");
    const lien = await screen.findByRole("link", { name: "Camille ROUX" });
    expect(lien).toHaveAttribute("href", "/lead/p3/fiche#bilan-revenus");
  });

  it("reste muette sans foyer", async () => {
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: null,
      membres: [],
    });
    const { container } = rendre();
    await new Promise((resoudre) => setTimeout(resoudre, 0));
    expect(container).toBeEmptyDOMElement();
  });

  it("un lead membre du foyer est atteignable comme les autres", async () => {
    /** Sans sa fiche, la moitié du foyer était inatteignable alors qu'elle
     *  porte sa part d'un bilan commun. */
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      foyer_id: "f1",
      membres: [{ id: "p3", prenom: "Camille", nom: "ROUX", statut: "lead" }],
    });
    rendre();
    const lien = await screen.findByRole("link", { name: "Camille ROUX" });
    expect(lien).toHaveAttribute("href", "/lead/p3/fiche");
  });
});
