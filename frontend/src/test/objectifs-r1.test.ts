/**
 * Les calculs de l'étiquette Objectifs.
 *
 * Le cas chiffré est celui de la maquette
 * (« 100 000 € sur 500 000 € de patrimoine financier »), refait à la main :
 * - disponibilités 30 000 + 150 000 = 180 000 € ; supports 220 000 € ;
 *   épargne retraite 100 000 € (PER) ; total 500 000 €, soit 36 / 44 / 20 %.
 *   Une seule définition du
 *   patrimoine financier ; l'immobilier (350 000 €), les crypto-actifs
 *   (15 000 €) et les titres de sociétés (25 000 €) n'entrent pas ;
 * - mobilisable : 180 000 - 30 000 de précaution = 150 000 € ;
 * - confié : 100 000 / 500 000 = 20 %.
 */
import { describe, expect, it } from "vitest";

import { patrimoineFinancier, repartitionPatrimoine, type PartPatrimoine } from "@/lib/bilan-patrimoine";
import { decouvertFinancier, partDuPatrimoineFinancier, repartitionFinanciere } from "@/lib/objectifs-r1";

const enNombre = (montant: string) => Number(montant.replace(/\s/g, "")) || 0;

const PLACEMENTS = [
  { type: "Compte courant", encours: "30000", bloc: "disponibilites" as const },
  { type: "Livret A", encours: "150000", bloc: "disponibilites" as const },
  { type: "Assurance-vie", encours: "220000", bloc: "investie" as const },
  { type: "PER individuel", encours: "100000", bloc: "retraite" as const },
  { type: "Crypto-actifs", encours: "15000", bloc: "alternatifs" as const },
];

describe("la répartition du patrimoine financier", () => {
  /* Les placements alternatifs en sont ; ni
     l'immobilier ni les titres de sociétés. */
  it("le cas chiffré : 180 000 · 220 000 · 100 000 · 15 000 = 515 000, immobilier et titres exclus", () => {
    const parts = repartitionFinanciere(repartitionPatrimoine(PLACEMENTS, 0, 350000, 25000, enNombre));
    expect(parts).toEqual([
      { code: "comptes", nom: "Disponibilités bancaires", valeur: 180000 },
      { code: "investie", nom: "Supports financiers", valeur: 220000 },
      { code: "retraite", nom: "Épargne retraite", valeur: 100000 },
      { code: "alternatifs", nom: "Placements alternatifs", valeur: 15000 },
    ]);
    expect(parts.reduce((t, p) => t + p.valeur, 0)).toBe(515000);
    expect(patrimoineFinancier(PLACEMENTS, 0, enNombre)).toBe(515000);
  });

  it("la somme des parts est LE patrimoine financier", () => {
    const parts = repartitionFinanciere(repartitionPatrimoine(PLACEMENTS, 12000, 350000, 25000, enNombre));
    expect(parts.reduce((t, p) => t + p.valeur, 0)).toBe(patrimoineFinancier(PLACEMENTS, 12000, enNombre));
    expect(decouvertFinancier(parts, patrimoineFinancier(PLACEMENTS, 12000, enNombre))).toBe(0);
  });

  it("un compte à -2 000 € ne se dessine pas ; parts 50 000 moins découvert 2 000 = 48 000", () => {
    const placements = [
      { type: "Compte courant", encours: "-2000", bloc: "disponibilites" as const },
      { type: "Assurance-vie", encours: "50000", bloc: "investie" as const },
    ];
    const parts = repartitionFinanciere(repartitionPatrimoine(placements, 0, 300000, 0, enNombre));
    const total = patrimoineFinancier(placements, 0, enNombre);
    expect(total).toBe(48000);
    expect(parts.map((p) => p.valeur)).toEqual([50000]);
    expect(parts.reduce((t, p) => t + p.valeur, 0) - decouvertFinancier(parts, total)).toBe(total);
  });

  it("une part vide tombe ; rien de financier, rien du tout", () => {
    const seulsSupports: PartPatrimoine[] = [
      { code: "immobilier", nom: "Immobilier", valeur: 300000 },
      { code: "investie", nom: "Supports financiers", valeur: 40000 },
    ];
    expect(repartitionFinanciere(seulsSupports).map((p) => p.code)).toEqual(["investie"]);
    expect(repartitionFinanciere([{ code: "immobilier", nom: "Immobilier", valeur: 300000 }])).toEqual([]);
  });
});

describe("la part du patrimoine financier confiée", () => {
  it("100 000 sur 500 000 : 20 %", () => {
    expect(partDuPatrimoineFinancier(100000, 500000)).toBe(20);
  });

  it("arrondie à l'entier, au-delà de 100 % possible, rien sans montant ni patrimoine", () => {
    expect(partDuPatrimoineFinancier(1000, 3000)).toBe(33);
    expect(partDuPatrimoineFinancier(600000, 500000)).toBe(120);
    expect(partDuPatrimoineFinancier(0, 500000)).toBeNull();
    expect(partDuPatrimoineFinancier(100000, 0)).toBeNull();
  });
});
