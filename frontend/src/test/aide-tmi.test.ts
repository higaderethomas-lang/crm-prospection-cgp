/**
 * Sous la TMI, l'aide « Barème estimé : 30 % », sans remplir le champ (la
 * TMI se saisit, jamais calculée). Le rendu dans la fiche :
 * `fiscalite-etiquette.test.tsx`.
 */
import { describe, expect, it } from "vitest";

import { aideTmiDuBareme, tmiDuBareme } from "@/lib/escalier-fiscal";

const sansEspaces = (t: string | null | undefined) => (t ?? "").replace(/[\xa0\u202f]/g, " ");

describe("l'aide de la TMI", () => {
  const BAREME = [
    { jusqu_a_euros: 11600, taux_pct: 0 },
    { jusqu_a_euros: 29579, taux_pct: 11 },
    { jusqu_a_euros: 84577, taux_pct: 30 },
    { jusqu_a_euros: 181917, taux_pct: 41 },
    { jusqu_a_euros: null, taux_pct: 45 },
  ];

  it("la tranche de l'escalier : 79 300 € pour 2 parts, 30 %", () => {
    expect(tmiDuBareme(79300, 2, BAREME)).toBe(30);
    expect(tmiDuBareme(null, 2, BAREME)).toBeNull();
    expect(tmiDuBareme(79300, 2, [])).toBeNull();
  });

  it("vide ou différente sur un revenu estimé : l'aide ; égale, ou l'alerte du barème la dit : rien", () => {
    expect(sansEspaces(aideTmiDuBareme("", 30, false))).toBe("Barème estimé : 30 %");
    expect(sansEspaces(aideTmiDuBareme("", 30, true))).toBe("Barème estimé : 30 %");
    expect(sansEspaces(aideTmiDuBareme("11%", 30, false))).toBe("Barème estimé : 30 %");
    expect(aideTmiDuBareme("30%", 30, false)).toBeNull();
    expect(aideTmiDuBareme("11%", 30, true)).toBeNull();
    expect(aideTmiDuBareme("", null, false)).toBeNull();
  });
});
