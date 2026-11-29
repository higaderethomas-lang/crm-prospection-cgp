/**
 * Une « Autre charge » porte trois montants,
 * Monsieur, Madame, Commun, comme les lignes prédéfinies. `montant` reste la
 * clé du commun : une ligne d'avant (montant unique) se lit commune, sans
 * réécriture. Le total des charges récurrentes, les charges du foyer, la
 * cible de précaution et l'imprimé (jumeau `bilan_precaution`) comptent les trois.
 */
import { describe, expect, it } from "vitest";

import {
  autresChargesLignesAnnuelles, chargesCourantesAnnuelles, chargesDuFoyer, chargesRenseignees,
  montantAutreCharge, synthesePrecaution, type AutreCharge,
} from "@/lib/bilan-precaution";
import type { ParametresBilan } from "@/lib/bilan-revenus";

const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {},
} as unknown as ParametresBilan;

const ligne = (champs: Partial<AutreCharge>): AutreCharge => ({ id: "a", libelle: "Garde", montant: "", ...champs });

describe("le montant d'une autre charge, ses trois cases", () => {
  it.each([
    ["Monsieur seul", { montantPersonne1: "1 200" }, 1200],
    ["Madame seule", { montantPersonne2: "600" }, 600],
    ["les trois", { montantPersonne1: "100", montantPersonne2: "200", montant: "300" }, 600],
    ["vide", {}, 0],
    ["ancienne donnée (montant unique, lu commun)", { montant: "500" }, 500],
    ["décimales", { montantPersonne1: "1 234,56", montant: "0,44" }, 1235],
    ["très gros montants", { montantPersonne1: "1 000 000", montantPersonne2: "2 500 000", montant: "500 000" }, 4_000_000],
  ] as const)("%s", (_nom, champs, attendu) => {
    expect(montantAutreCharge(ligne(champs))).toBe(attendu);
  });

  it("une ligne d'avant sans clé de personne, ou mal formée, ne casse rien", () => {
    expect(montantAutreCharge({ id: "x", libelle: "", montant: "800" } as AutreCharge)).toBe(800);
    expect(montantAutreCharge({} as AutreCharge)).toBe(0);
  });
});

describe("les trois montants comptent partout", () => {
  const fiche = {
    autresChargesLignes: [
      ligne({ id: "a", montantPersonne1: "1200" }),
      ligne({ id: "b", montantPersonne2: "600" }),
      ligne({ id: "c", montantPersonne1: "100", montantPersonne2: "200", montant: "300" }),
      ligne({ id: "d" }),
      { id: "e", libelle: "Ancienne", montant: "500" },
    ],
  };

  it("le total des lignes : 1 200 + 600 + 600 + 0 + 500 = 2 900", () => {
    expect(autresChargesLignesAnnuelles(fiche)).toBe(2900);
  });

  it("les charges courantes et les charges du foyer (ligne « Charges récurrentes »)", () => {
    expect(chargesCourantesAnnuelles(fiche)).toBe(2900);
    expect(chargesDuFoyer(fiche, P)).toEqual({ recurrentes: 2900, emprunts: 0, fiscales: 0, total: 2900 });
  });

  it("la cible de précaution : 2 900 / 12 x 3 mois = 725", () => {
    expect(synthesePrecaution(fiche, P).cibleAuto).toBeCloseTo(725, 10);
  });

  it("une charge saisie au nom de Madame seule renseigne les charges", () => {
    expect(chargesRenseignees({ autresChargesLignes: [ligne({ montantPersonne2: "50" })] }, P)).toBe(true);
    expect(chargesRenseignees({ autresChargesLignes: [ligne({})] }, P)).toBe(false);
  });
});
