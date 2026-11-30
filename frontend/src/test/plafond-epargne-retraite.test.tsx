/**
 * Plafond d'épargne retraite : enveloppe personnelle, plafonds affichés SÉPARÉMENT pour chaque déclarant, jamais
 * cumulés.
 */
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PropositionExtraction } from "@/lib/api-types";

const propositions = vi.hoisted(() => ({ elements: [] as unknown[] }));
vi.mock("@/hooks/useCrm", () => ({
  usePropositionsExtraction: () => ({ data: { elements: propositions.elements } }),
}));

import { PlafondEpargneRetraiteCard } from "@/components/crm/PlafondEpargneRetraiteCard";

const ligne = (champ: string, valeur: string): PropositionExtraction =>
  ({ champ, valeur, piece_id: "p1", statut: "proposee" }) as unknown as PropositionExtraction;

describe("PlafondEpargneRetraiteCard", () => {
  beforeEach(() => { propositions.elements = []; });

  it("couple : les deux plafonds côte à côte, aucun cumul du foyer", () => {
    propositions.elements = [
      ligne("plafond_epargne_retraite", "6240"),
      ligne("plafond_epargne_retraite_declarant_2", "4100"),
    ];
    render(<PlafondEpargneRetraiteCard personneId="x" />);
    expect(screen.getByText(/6\s?240/)).toBeInTheDocument();
    expect(screen.getByText(/4\s?100/)).toBeInTheDocument();
    expect(screen.queryByText(/cumul du foyer/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/10\s?340/)).not.toBeInTheDocument();
  });

  it("déclarant seul : un montant, sans cumul", () => {
    propositions.elements = [ligne("plafond_epargne_retraite", "6240")];
    render(<PlafondEpargneRetraiteCard personneId="x" />);
    expect(screen.queryByText(/cumul du foyer/i)).not.toBeInTheDocument();
  });
});
