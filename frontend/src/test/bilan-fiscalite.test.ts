import { describe, expect, it } from "vitest";

import { sousPlafonnement, tmiCalculee, totalNiches } from "@/lib/bilan-fiscalite";

const TRANCHES = [
  { jusqu_a_euros: 11294, taux_pct: 0 }, { jusqu_a_euros: 28797, taux_pct: 11 },
  { jusqu_a_euros: 82341, taux_pct: 30 }, { jusqu_a_euros: null, taux_pct: 45 },
];
const enNombre = (s: string) => Number(s) || 0;

describe("la TMI calculée", () => {
  it("place le quotient familial dans le barème", () => {
    expect(tmiCalculee(60000, 2, TRANCHES)).toBe("30%");
    expect(tmiCalculee(60000, 4, TRANCHES)).toBe("11%");
  });

  it("une part par défaut, et rien sans revenu", () => {
    expect(tmiCalculee(20000, 0, TRANCHES)).toBe("11%");
    expect(tmiCalculee(0, 2, TRANCHES)).toBeNull();
  });
});

describe("la jauge des niches", () => {
  it("compte l'avantage fiscal, pas la dépense, et oublie ce qui est échu", () => {
    const lignes = [
      { dispositif: "Pinel", montant: "4000", anneeFin: "2030" },
      { dispositif: "Duflot", montant: "3000", anneeFin: "2024" },
    ];
    expect(totalNiches(lignes, 2000, enNombre, 2026)).toBe(5000);
  });
});

describe("la jauge des niches ignore ce qui est hors plafonnement", () => {
  it("garde Pinel, écarte Dons et Malraux", () => {
    const lignes = [
      { dispositif: "Pinel", montant: "2000", anneeFin: "" },
      { dispositif: "Dons", montant: "1000", anneeFin: "" },
      { dispositif: "Malraux", montant: "5000", anneeFin: "" },
    ];
    expect(totalNiches(sousPlafonnement(lignes), 0, Number)).toBe(2000);
  });
});
