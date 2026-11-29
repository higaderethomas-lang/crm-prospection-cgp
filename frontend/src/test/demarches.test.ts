import { describe, expect, it } from "vitest";

import { demarcheVierge, relanceDue, totalFondsRecus } from "@/lib/demarches";

const n = (s: string) => Number(s) || 0;
const AU = new Date(2026, 11, 20);

describe("le suivi des démarches", () => {
  it("relance à J+15 si les fonds ne sont pas reçus", () => {
    const base = { ...demarcheVierge(), statut: "attente_fonds" };
    expect(relanceDue({ ...base, dateLancement: "2026-12-05" }, AU)).toBe(true);
    expect(relanceDue({ ...base, dateLancement: "2026-12-06" }, AU)).toBe(false);
  });
  it("jamais de relance une fois les fonds reçus, ni avant le lancement", () => {
    expect(relanceDue({ ...demarcheVierge(), statut: "fonds_recus", dateLancement: "2026-01-01" }, AU)).toBe(false);
    expect(relanceDue({ ...demarcheVierge(), statut: "a_lancer", dateLancement: "2026-01-01" }, AU)).toBe(false);
  });
  it("totalise les fonds reçus pour le R2", () => {
    const l = [
      { ...demarcheVierge(), statut: "fonds_recus", montant: "10000" },
      { ...demarcheVierge(), statut: "attente_fonds", montant: "5000" },
      { ...demarcheVierge(), statut: "fonds_recus", montant: "2500" },
    ];
    expect(totalFondsRecus(l, n)).toBe(12500);
  });
});
