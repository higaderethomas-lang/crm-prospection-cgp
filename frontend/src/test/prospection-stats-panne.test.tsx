/**
 * Tuiles de prospection en panne : « Appelés », « Décrochés » et
 * « RDV pris » ne doivent pas afficher 0 quand la requête échoue, sans
 * rien dire. Un zéro est un chiffre ; la panne rend un tiret, comme les
 * tuiles sans valeur de la conformité et le CA estimé.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

import { ProspectionStats } from "@/components/crm/ProspectionStats";
import * as hooks from "@/hooks/useCrm";

function rendre(etat: Partial<ReturnType<typeof hooks.useStatsProspection>>) {
  vi.spyOn(hooks, "useStatsProspection").mockReturnValue(
    etat as ReturnType<typeof hooks.useStatsProspection>,
  );
  render(<ProspectionStats filtresEquipe={{}} segment="mois" />);
}

function valeurDe(libelle: string): string | null | undefined {
  // Le libellé précède la valeur.
  return screen.getByText(libelle).nextElementSibling?.textContent;
}

describe("ProspectionStats", () => {
  it("en panne, un tiret et jamais un zéro", () => {
    rendre({ data: undefined, isPending: false, isError: true });
    expect(valeurDe("Appelés")).toBe("-");
    expect(valeurDe("Décrochés")).toBe("-");
    expect(valeurDe("RDV pris")).toBe("-");
  });

  it("chargées, les tuiles disent leurs chiffres, zéros compris", () => {
    rendre({
      data: {
        leads: 4, appeles: 3, decroches: 2, rdv_pris: 0,
        taux_decroche_pct: 66.7, taux_rdv_pct: 0,
      } as never,
      isPending: false, isError: false,
    });
    expect(valeurDe("Appelés")).toBe("3");
    expect(valeurDe("Décrochés")).toMatch(/^2 \(/);
    expect(valeurDe("RDV pris")).toMatch(/^0 \(/);
  });
});
