/**
 * Charges et revenus.
 *
 * « Charges annuelles du foyer » en trois lignes, Charges récurrentes
 * (taxe foncière comprise, le total de la carte), Emprunts (mensualités x 12),
 * Fiscalité. La pension se saisit et se lit en €/mois, stockée en €/an.
 * En mensuel : revenus actuels, pensions, taux de remplacement, perte.
 *
 * LE FOYER DE DÉMO, refait à la main (Karen Faure et Martin Whitman, roster) :
 * - revenus nets saisis : 52 000 (Karen) + 26 800 (Martin) de salaires, un T2
 *   loué 12 000 au réel avec 4 000 de charges, compté à son loyer brut (les
 *   charges ne jouent que sur l'imposable) ;
 *   90 800 €/an ;
 * - charges récurrentes : 1 000 de taxe foncière + 2 400 de pension versée
 *   + 6 000 d'emploi à domicile + 1 200 de prévoyance = 10 600 €/an ;
 * - emprunts : 2 600 €/mois x 12 = 31 200 €/an ; fiscalité : 5 657 € d'impôt ;
 *   total 10 600 + 31 200 + 5 657 = 47 457 €/an ;
 * - endettement bancaire : revenus (90 800 - 12 000 + 70 % x 12 000) / 12
 *   = 7 266,67 €/mois ; charges 2 600 + 2 400 / 12 = 2 800 €/mois ; taux
 *   2 800 / 7 266,67 = 38,53 %, au-delà de 35 % : capacité 2 543,33 - 2 800 < 0 ;
 * - retraite : pensions 2 000 + 1 300 = 3 300 €/mois, plus 12 000 / 12 = 1 000
 *   €/mois de loyers qui continuent ; revenus actuels 90 800 / 12 = 7 566,67
 *   €/mois ; taux de remplacement 4 300 / 7 566,67 = 56,83 % ; perte -43,17 %.
 */
import { describe, expect, it } from "vitest";
import { syntheseCredits, type Credit } from "@/lib/bilan-credits";
import { chargesDuFoyer } from "@/lib/bilan-precaution";
import { lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan } from "@/lib/bilan-revenus";
import { annuelDepuisMensuel, mensuelDepuisAnnuel } from "@/lib/pension-mensuelle";
import { revenusDuFoyerALaRetraite } from "@/lib/revenus-retraite";
import { syntheseCharges } from "@/lib/synthese-charges";

const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    prelevements_sociaux_pct: 17.2,
  },
} as unknown as ParametresBilan;

const FOYER_DE_DEMO: Record<string, unknown> = {
  revenus: [
    { id: "r1", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "52000" },
    { id: "r2", titulaire: "personne2", categorie: "traitements_salaires", montant_net: "26800" },
  ],
  biensImmobiliers: [{
    type: "Investissement locatif", description: "T2 Tours", valeur: "180000", loyerAnnuel: "12000",
    regimeFiscalLoyers: "reel", chargesDeductibles: "4000", attribution: "Commun",
  }],
  taxeFonciere: "1000",
  pensionsAlimentairesPersonne2: "2400",
  salariesDomicile: "6000",
  prevoyanceChargesPersonne1: "1200",
  credits: [{
    id: "c1", type: "immo_locatif", libelle: "Prêt T2 Tours", titulaire: "personne1",
    mensualite: "2600", capital_restant_du: "150000",
  }],
  impotRevenu: "5657",
};

describe("« Charges annuelles du foyer » en trois lignes", () => {
  it("la taxe foncière passe dans les charges récurrentes ; les emprunts sont les seules mensualités", () => {
    expect(syntheseCharges({ recurrentes: 12000, emprunts: 18000, taxesFoncieres: 1200, impotRevenu: 6000, ifi: 0, cehr: 0 }))
      .toEqual({ recurrentes: 13200, emprunts: 18000, fiscales: 6000, total: 37200 });
  });

  it("foyer de démo : 10 600 + 31 200 + 5 657 = 47 457 €/an, les trois lignes somment le total", () => {
    const charges = chargesDuFoyer(FOYER_DE_DEMO, P);
    expect(charges).toEqual({ recurrentes: 10600, emprunts: 31200, fiscales: 5657, total: 47457 });
    expect(charges.recurrentes + charges.emprunts + charges.fiscales).toBe(charges.total);
  });
});

describe("le foyer de démo est endetté au-delà de 35 %", () => {
  it("38,53 % d'endettement bancaire, aucune mensualité disponible", () => {
    const revenus = synthese(lignesDuBilan(FOYER_DE_DEMO.revenus as LigneRevenu[], FOYER_DE_DEMO.biensImmobiliers as never), P);
    expect(revenus.netRecurrent).toBe(90800);
    const s = syntheseCredits(FOYER_DE_DEMO.credits as Credit[], P, {
      netRecurrent: revenus.netRecurrent, netLocatif: revenus.netLocatif, brutLocatif: revenus.brutLocatif,
      pensionsVersees: 2400,
    });
    expect(s.tauxEndettementBancairePct).toBeCloseTo(38.532, 2);
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(-256.67, 1);
  });
});

describe("la pension se saisit en €/mois, stockée en €/an", () => {
  it("÷ 12 à l'affichage, × 12 à l'enregistrement", () => {
    expect(mensuelDepuisAnnuel("24000")).toBe("2000");
    expect(mensuelDepuisAnnuel("24 000")).toBe("2000");
    expect(mensuelDepuisAnnuel("50000")).toBe("4166.67");
    expect(mensuelDepuisAnnuel("")).toBe("");
    expect(annuelDepuisMensuel("2000")).toBe("24000");
    expect(annuelDepuisMensuel("1300,5")).toBe("15606");
    expect(annuelDepuisMensuel("")).toBe("");
    expect(annuelDepuisMensuel(" ")).toBe("");
  });
});

describe("la sensibilisation en mensuel, sur le foyer de démo", () => {
  it("7 567 €/mois aujourd'hui, 3 300 €/mois de pensions, 57 % de remplacement, -43 %", () => {
    const revenus = synthese(lignesDuBilan(FOYER_DE_DEMO.revenus as LigneRevenu[], FOYER_DE_DEMO.biensImmobiliers as never), P);
    const r = revenusDuFoyerALaRetraite({ details: revenus.details, pensions: ["24000", "15600"], noms: ["Karen", "Martin"] });
    expect(r).not.toBeNull();
    expect(r!.actuelsMensuels).toBeCloseTo(7566.67, 2);
    expect(r!.pensionsMensuelles).toBeCloseTo(3300, 2);
    expect(r!.patrimoineMensuel).toBeCloseTo(1000, 2);
    expect(r!.mensuel).toBeCloseTo(4300, 2);
    expect(r!.tauxRemplacementPct).toBeCloseTo(56.828, 2);
    expect(r!.ecartPct).toBeCloseTo(-43.172, 2);
  });

  it("une pension manque : ni taux ni perte, la ligne dit qui", () => {
    const revenus = synthese(lignesDuBilan(FOYER_DE_DEMO.revenus as LigneRevenu[], FOYER_DE_DEMO.biensImmobiliers as never), P);
    const r = revenusDuFoyerALaRetraite({ details: revenus.details, pensions: ["24000", ""], noms: ["Karen", "Martin"] });
    expect(r!.tauxRemplacementPct).toBeNull();
    expect(r!.ecartPct).toBeNull();
    expect(r!.manquantes).toEqual(["Martin"]);
  });
});
