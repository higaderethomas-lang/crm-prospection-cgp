import { describe, expect, it } from "vitest";

import { anneeQuiExpire, anneesAffichees, cumulPlafonds } from "@/lib/plafonds-retraite";

const n = (s: string) => Number(s) || 0;
const AU = new Date(2026, 10, 8);

describe("les plafonds d'épargne retraite par année", () => {
  it("affiche 2026, 2025, 2024, 2023", () => {
    expect(anneesAffichees(AU)).toEqual(["2026", "2025", "2024", "2023"]);
  });
  it("cumule les quatre années, et ignore les plus anciennes", () => {
    expect(cumulPlafonds({ "2026": "4000", "2025": "3000", "2024": "2000", "2023": "1000", "2022": "999" }, n, AU)).toBe(10000);
  });
  it("signale l'année la plus ancienne seulement si elle porte un montant", () => {
    expect(anneeQuiExpire({ "2023": "1500" }, n, AU)).toBe("2023");
    expect(anneeQuiExpire({ "2026": "4000" }, n, AU)).toBeNull();
  });
});
