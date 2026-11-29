/**
 * Le taux d'endettement et la capacité d'emprunt résiduelle :
 * mensualités, assurance comprise, rapportées aux revenus, face au
 * seuil de 35 %. Méthode bancaire : revenus locatifs retenus à 70 %, pensions
 * alimentaires versées ajoutées aux charges.
 */
import { describe, expect, it } from "vitest";

import { syntheseCredits, type Credit } from "@/lib/bilan-credits";
import type { ParametresBilan } from "@/lib/bilan-revenus";

const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {}, revenus: {},
} as unknown as ParametresBilan;

const AU = new Date("2026-01-01");

/** Un crédit à mensualité saisie : 1 000 €/mois, sans calcul d'amortissement. */
const CREDIT_1000: Credit = {
  id: "c1", type: "consommation", titulaire: "foyer", mensualite: "1 000",
  capital_restant_du: "50 000", periodicite: "mensuelle", nature: "amortissable",
};

describe("le taux d'endettement", () => {
  it("rapporte les mensualités aux revenus mensuels", () => {
    const s = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    // 1 000 / 5 000 = 20 %.
    expect(s.tauxEndettementPct).toBeCloseTo(20, 5);
    expect(s.tauxEndettementBancairePct).toBeCloseTo(20, 5);
  });

  it("la méthode bancaire ne retient que 70 % des revenus locatifs", () => {
    const s = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 20000 }, AU);
    // Brut : 1 000 / 5 000 = 20 %. Bancaire : revenus 60 000 - 20 000 x 30 % = 54 000, soit 4 500 /mois.
    expect(s.tauxEndettementPct).toBeCloseTo(20, 5);
    expect(s.tauxEndettementBancairePct).toBeCloseTo((1000 / 4500) * 100, 5);
  });

  it("les loyers BRUTS comptent pour 70 %, pas leur net après prélèvements", () => {
    // 3 000 €/mois de revenus nets + 1 000 €/mois de loyers bruts (net estimé à 17,2 % : 828 €),
    // mensualité 1 000 € : 1 000 / (3 000 + 700) = 27,0 %. Jumeau de `test_bilan_credits.py`.
    const s = syntheseCredits(
      [CREDIT_1000], P, { netRecurrent: 36000 + 9936, netLocatif: 9936, brutLocatif: 12000 }, AU,
    );
    expect(s.tauxEndettementBancairePct).toBeCloseTo((1000 / 3700) * 100, 5);
    expect(s.tauxEndettementBancairePct).toBeCloseTo(27.03, 2);
    // Et la capacité d'emprunt part de la même base : 35 % de 3 700, moins 1 000.
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(3700 * 0.35 - 1000, 5);
  });

  it("les pensions alimentaires versées s'ajoutent aux charges, côté bancaire seulement", () => {
    const sans = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    const avec = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 0, pensionsVersees: 12000 }, AU);
    // 12 000 €/an = 1 000 €/mois de plus : (1 000 + 1 000) / 5 000 = 40 %.
    expect(avec.tauxEndettementBancairePct).toBeCloseTo(40, 5);
    expect(avec.tauxEndettementPct).toBeCloseTo(sans.tauxEndettementPct!, 5);
  });

  it("sans revenus, pas de taux inventé", () => {
    const s = syntheseCredits([CREDIT_1000], P, { netRecurrent: 0, netLocatif: 0 }, AU);
    expect(s.tauxEndettementPct).toBeNull();
    expect(s.tauxEndettementBancairePct).toBeNull();
  });
});

describe("la capacité d'emprunt résiduelle", () => {
  it("est la mensualité encore disponible avant d'atteindre 35 %", () => {
    const s = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    // 35 % de 5 000 = 1 750, moins 1 000 déjà engagés.
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(750, 5);
  });

  it("devient négative quand le seuil est dépassé : c'est le signal", () => {
    const s = syntheseCredits([CREDIT_1000], P, { netRecurrent: 36000, netLocatif: 0 }, AU);
    // 35 % de 3 000 = 1 050, moins 1 000 : encore 50 ; à 30 000 de revenus, 875 - 1 000 < 0.
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(50, 5);
    const depasse = syntheseCredits([CREDIT_1000], P, { netRecurrent: 30000, netLocatif: 0 }, AU);
    expect(depasse.capaciteResiduelleMensuelle).toBeLessThan(0);
  });

  it("compte les pensions versées : elles réduisent la capacité", () => {
    const sans = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    const avec = syntheseCredits([CREDIT_1000], P, { netRecurrent: 60000, netLocatif: 0, pensionsVersees: 6000 }, AU);
    expect(sans.capaciteResiduelleMensuelle! - avec.capaciteResiduelleMensuelle!).toBeCloseTo(500, 5);
  });

  it("sans crédit, toute la capacité du seuil reste disponible", () => {
    const s = syntheseCredits([], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(1750, 5);
  });
});
