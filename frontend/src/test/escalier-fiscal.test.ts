/**
 * L'escalier du barème. Chaque marche est une
 * tranche : hauteur = taux, largeur = revenu imposé dans la tranche. Seuils du
 * barème × nombre de parts du foyer (× 1, × 2, × 2,5), sans plafonnement du
 * quotient. Base : le revenu imposable saisi depuis l'avis.
 */
import { describe, expect, it } from "vitest";

import { alerteTmi, escalierFiscal, revenuImposableSaisi } from "@/lib/escalier-fiscal";

/* Barème des revenus 2025 (paramètres du bilan, défaut 2026). */
const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 },
  { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 },
  { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];

describe("escalierFiscal : une marche par tranche", () => {
  it("60 000 € pour une part : 11 600 à 0 %, 17 979 à 11 %, 30 421 à 30 %, TMI 30 %", () => {
    const { marches, tmiEstimeePct } = escalierFiscal(60000, 1, BAREME);
    expect(marches.map((m) => m.tauxPct)).toEqual([0, 11, 30, 41, 45]);
    expect(marches.map((m) => Math.round(m.montant))).toEqual([11600, 17979, 30421, 0, 0]);
    expect(marches.map((m) => m.atteinte)).toEqual([true, true, true, false, false]);
    expect(marches.map((m) => m.tmi)).toEqual([false, false, true, false, false]);
    expect(tmiEstimeePct).toBe(30);
  });

  it("les seuils sont multipliés par le nombre de parts (couple, 2 parts)", () => {
    const { marches, tmiEstimeePct } = escalierFiscal(60000, 2, BAREME);
    expect(marches.map((m) => [m.seuilBas, m.seuilHaut])).toEqual([
      [0, 23200], [23200, 59158], [59158, 169154], [169154, 363834], [363834, null],
    ]);
    expect(marches.map((m) => Math.round(m.montant))).toEqual([23200, 35958, 842, 0, 0]);
    expect(tmiEstimeePct).toBe(30);
  });

  it("× 2,5 avec un enfant, sans plafonnement du quotient familial", () => {
    const { marches, tmiEstimeePct } = escalierFiscal(70000, 2.5, BAREME);
    expect(marches[1].seuilHaut).toBeCloseTo(73947.5);
    expect(Math.round(marches[1].montant)).toBe(41000);
    expect(tmiEstimeePct).toBe(11);
  });

  it("la dernière tranche n'a pas de plafond", () => {
    const { marches, tmiEstimeePct } = escalierFiscal(250000, 1, BAREME);
    expect(Math.round(marches[4].montant)).toBe(250000 - 181917);
    expect(marches[4].seuilHaut).toBeNull();
    expect(tmiEstimeePct).toBe(45);
  });

  it("un revenu nul : seule la tranche à 0 % est atteinte, TMI 0 %", () => {
    const { marches, tmiEstimeePct } = escalierFiscal(0, 1, BAREME);
    expect(marches.map((m) => m.atteinte)).toEqual([true, false, false, false, false]);
    expect(tmiEstimeePct).toBe(0);
  });

  it("un revenu tout juste au seuil reste dans la tranche du dessous", () => {
    expect(escalierFiscal(11600, 1, BAREME).tmiEstimeePct).toBe(0);
    expect(escalierFiscal(11601, 1, BAREME).tmiEstimeePct).toBe(11);
  });

  it("des parts absentes ou nulles valent une part", () => {
    expect(escalierFiscal(60000, 0, BAREME).marches[0].seuilHaut).toBe(11600);
  });

  it("sans barème : aucune marche, aucune TMI", () => {
    expect(escalierFiscal(60000, 1, [])).toEqual({ marches: [], tmiEstimeePct: null });
  });
});

describe("revenuImposableSaisi : la base vient de l'avis", () => {
  it("absent ou vide : rien (état vide)", () => {
    expect(revenuImposableSaisi(undefined)).toBeNull();
    expect(revenuImposableSaisi("")).toBeNull();
    expect(revenuImposableSaisi("  ")).toBeNull();
    expect(revenuImposableSaisi("abc")).toBeNull();
  });
  it("un montant saisi, espaces de milliers compris", () => {
    expect(revenuImposableSaisi("45 000")).toBe(45000);
    expect(revenuImposableSaisi("0")).toBe(0);
  });
});

describe("alerteTmi : TMI saisie et TMI estimée", () => {
  it("différentes : alerte discrète", () => {
    expect(alerteTmi("30%", 41)?.replace(/[\xa0\u202f]/g, " ")).toBe("TMI saisie 30 %, estimation 41 % : à vérifier");
    expect(alerteTmi("30", 41)).not.toBeNull();
    expect(alerteTmi("30 %", 41)).not.toBeNull();
  });
  it("égales : rien", () => {
    expect(alerteTmi("30%", 30)).toBeNull();
  });
  it("pas de TMI saisie, ou pas d'estimation : rien", () => {
    expect(alerteTmi("", 41)).toBeNull();
    expect(alerteTmi(undefined, 41)).toBeNull();
    expect(alerteTmi("30%", null)).toBeNull();
  });
});
