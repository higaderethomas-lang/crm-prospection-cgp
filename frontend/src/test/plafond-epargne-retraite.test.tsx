/**
 * Plafond d'épargne retraite : enveloppe personnelle, plafonds affichés SÉPARÉMENT pour chaque déclarant, jamais
 * cumulés.
 */
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PropositionExtraction } from "@/lib/api-types";

const propositions = vi.hoisted(() => ({ elements: [] as unknown[] }));
vi.mock("@/hooks/useCrm", () => ({
}));

import { PlafondEpargneRetraiteCard } from "@/components/crm/PlafondEpargneRetraiteCard";

const ligne = (champ: string, valeur: string): PropositionExtraction =>
  ({ champ, valeur, piece_id: "p1", statut: "proposee" }) as unknown as PropositionExtraction;

describe("PlafondEpargneRetraiteCard", () => {
  beforeEach(() => { propositions.elements = []; });

  it("déclarant seul : un montant, sans cumul", () => {
    propositions.elements = [ligne("plafond_epargne_retraite", "6240")];
    render(<PlafondEpargneRetraiteCard personneId="x" />);
    expect(screen.queryByText(/cumul du foyer/i)).not.toBeInTheDocument();
  });
});
