/**
 * La répartition par personne en barres : sommes, pourcentages, arrondis,
 * cas extrêmes.
 */
import { describe, expect, it } from "vitest";

import {
  arrondisQuiSomment, CLE_NON_ATTRIBUE, repartitionAffichable, repartitionParPersonne,
} from "@/lib/repartition-par-personne";

const COUPLE = [
  { cle: "p1", libelle: "Romy", toujours: true },
  { cle: "p2", libelle: "Jean", toujours: true },
  { cle: "commun", libelle: "Commun", toujours: true },
];

describe("arrondisQuiSomment", () => {
  it("trois tiers de 100 € : 34 + 33 + 33, la somme reste 100", () => {
    expect(arrondisQuiSomment([100 / 3, 100 / 3, 100 / 3])).toEqual([34, 33, 33]);
  });

  it("des centimes qui s'accumulent : la somme des arrondis est l'arrondi de la somme", () => {
    const valeurs = [0.4, 0.4, 0.4];
    expect(arrondisQuiSomment(valeurs).reduce((a, b) => a + b, 0)).toBe(1);
  });

  it("des valeurs négatives : la somme suit l'arrondi de l'affichage", () => {
    // 150 000,3 s'affiche 150 000 : arrondies chacune, 200 001 - 50 000 feraient 150 001.
    expect(arrondisQuiSomment([200_000.6, -50_000.3])).toEqual([200_000, -50_000]);
    expect(arrondisQuiSomment([-2.5])).toEqual([-3]);
  });

  it("des entiers restent tels quels", () => {
    expect(arrondisQuiSomment([1, 2, 3])).toEqual([1, 2, 3]);
  });
});

describe("repartitionParPersonne", () => {
  it("le cas chiffré : 400 000 / 250 000 / 350 000 sur 1 000 000 : 40 / 25 / 35 %, barres = pourcentages", () => {
    const r = repartitionParPersonne(COUPLE, [
      { cle: "p1", montant: 300_000 }, { cle: "p1", montant: 100_000 },
      { cle: "p2", montant: 250_000 }, { cle: "commun", montant: 350_000 },
    ]);
    expect(r.total).toBe(1_000_000);
    expect(r.lignes.map((l) => [l.libelle, l.montant, l.pourcentage])).toEqual([
      ["Romy", 400_000, 40], ["Jean", 250_000, 25], ["Commun", 350_000, 35],
    ]);
    expect(r.lignes.map((l) => Math.round(l.largeur))).toEqual([40, 25, 35]);
  });

  it("trois parts égales : 34 + 33 + 33 = 100 %, les montants somment le total", () => {
    const r = repartitionParPersonne(COUPLE, [
      { cle: "p1", montant: 100 }, { cle: "p2", montant: 100 }, { cle: "commun", montant: 100 },
    ]);
    expect(r.lignes.map((l) => l.pourcentage)).toEqual([34, 33, 33]);
    expect(r.lignes.reduce((s, l) => s + (l.pourcentage ?? 0), 0)).toBe(100);
  });

  it("des centimes : la somme des lignes affichées est le total affiché, à l'euro", () => {
    const r = repartitionParPersonne(COUPLE, [
      { cle: "p1", montant: 1000.4 }, { cle: "p2", montant: 1000.4 }, { cle: "commun", montant: 1000.4 },
    ]);
    expect(r.total).toBe(3001);
    expect(r.lignes.reduce((s, l) => s + l.montant, 0)).toBe(3001);
  });

  it("un détenteur à 0 € : gardé s'il est `toujours`, tombé sinon", () => {
    const r = repartitionParPersonne(
      [...COUPLE, { cle: "enfants", libelle: "Enfants" }],
      [{ cle: "p1", montant: 500 }, { cle: "enfants", montant: 0 }],
    );
    expect(r.lignes.map((l) => [l.libelle, l.montant, l.pourcentage])).toEqual([
      ["Romy", 500, 100], ["Jean", 0, 0], ["Commun", 0, 0],
    ]);
  });

  it("un détenteur négatif sous un total positif : 133 % et -33 %, qui somment 100 %", () => {
    const r = repartitionParPersonne(COUPLE.slice(0, 2), [
      { cle: "p1", montant: 200_000 }, { cle: "p2", montant: -50_000 },
    ]);
    expect(r.total).toBe(150_000);
    expect(r.lignes.map((l) => [l.montant, l.pourcentage, l.negatif])).toEqual([
      [200_000, 133, false], [-50_000, -33, true],
    ]);
    // Les barres : 200 000 / 250 000 et 50 000 / 250 000.
    expect(r.lignes.map((l) => l.largeur)).toEqual([80, 20]);
  });

  it("un total négatif ou nul : aucun pourcentage, les montants restent signés", () => {
    const negatif = repartitionParPersonne(COUPLE.slice(0, 2), [
      { cle: "p1", montant: 10_000 }, { cle: "p2", montant: -60_000 },
    ]);
    expect(negatif.total).toBe(-50_000);
    expect(negatif.lignes.map((l) => l.pourcentage)).toEqual([null, null]);
    const nul = repartitionParPersonne(COUPLE.slice(0, 2), []);
    expect(nul.total).toBe(0);
    expect(nul.lignes.map((l) => [l.montant, l.pourcentage, l.largeur])).toEqual([[0, null, 0], [0, null, 0]]);
  });

  it("une clé inconnue va à « Non attribué », en dernier : le total reste juste", () => {
    const r = repartitionParPersonne(COUPLE, [{ cle: "p1", montant: 700 }, { cle: "?", montant: 300 }]);
    expect(r.lignes.map((l) => [l.cle, l.libelle, l.montant, l.pourcentage])).toEqual([
      ["p1", "Romy", 700, 70], ["p2", "Jean", 0, 0], ["commun", "Commun", 0, 0],
      [CLE_NON_ATTRIBUE, "Non attribué", 300, 30],
    ]);
  });

  it("de très gros montants : exacts à l'euro", () => {
    const r = repartitionParPersonne(COUPLE, [
      { cle: "p1", montant: 12_345_678_901 }, { cle: "p2", montant: 98_765_432_109 }, { cle: "commun", montant: 1 },
    ]);
    expect(r.total).toBe(111_111_111_011);
    expect(r.lignes.map((l) => l.pourcentage)).toEqual([11, 89, 0]);
  });

  it("une seule ligne n'est pas une répartition", () => {
    const seule = repartitionParPersonne([{ cle: "p1", libelle: "Romy", toujours: true }], [{ cle: "p1", montant: 10 }]);
    expect(repartitionAffichable(seule)).toBe(false);
    // Un couple sans rien de saisi : trois lignes à 0 € ne se montrent pas.
    expect(repartitionAffichable(repartitionParPersonne(COUPLE, []))).toBe(false);
    expect(repartitionAffichable(repartitionParPersonne(COUPLE, [{ cle: "commun", montant: 1 }]))).toBe(true);
  });
});
