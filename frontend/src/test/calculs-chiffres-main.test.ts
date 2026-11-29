/**
 * Cas chiffrés à la main (oracle indépendant), gardés en non-régression.
 * Mêmes cas, mêmes chiffres que `backend/tests/test_audit_calculs.py`.
 *
 * - Fiscalité : seuils × parts du quotient, TMI au seuil exact et un
 *   euro au-dessus, impôt estimé, plafonnement du quotient et décote, de 1 à
 *   5 parts ;
 * - loyers au brut : indicateurs du budget (précaution proposée, taux
 *   d'endettement, capacité d'emprunt, taux de remplacement), plafond exact
 *   du micro-foncier, centimes d'un bien à 60 / 40, espaces insécables ;
 * - une autre charge à trois montants.
 */
import { describe, expect, it } from "vitest";
import { lignesDuBilan, synthese, type ParametresBilan, type TrancheBaremeIR } from "@/lib/bilan-revenus";
import { syntheseCredits, type Credit } from "@/lib/bilan-credits";
import { autresChargesLignesAnnuelles, chargesDuFoyer, precautionProposee } from "@/lib/bilan-precaution";
import { revenusDuFoyerCalcules } from "@/lib/impot-revenu";
import { decoteDuFoyer, impotEstime, revenuImposableEstime } from "@/lib/estimation-impot";
import { escalierFiscal } from "@/lib/escalier-fiscal";
import { partsDuQuotient, tmiCalculee } from "@/lib/bilan-fiscalite";
import { partsDeBaseDuFoyer, partsRetenuesDeLaFiche, plafonnementDuQuotient } from "@/lib/parts-fiscales";
import { revenusDuFoyerALaRetraite } from "@/lib/revenus-retraite";

/* Les réglages de 2026 (`parametres_bilan.defauts`), recopiés. */
const BAREME: TrancheBaremeIR[] = [
  { jusqu_a_euros: 11600, taux_pct: 0 }, { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 }, { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];
const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    mois_epargne_precaution: 6,
    bareme_ir_1_part: BAREME,
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
    plafonnement_quotient_familial: { demi_part_euros: 1807, parent_isole_euros: 4262, veuf_euros: 2011, invalidite_euros: 1801 },
    decote: { seuil_celibataire_euros: 1982, seuil_couple_euros: 3277, montant_celibataire_euros: 897, montant_couple_euros: 1483, taux_pct: 45.25 },
  },
} as unknown as ParametresBilan;

const enfants = (n: number) => Array.from({ length: n }, () => ({ aCharge: true }));
const situations: Record<string, { situationMatrimoniale: string; enfants: { aCharge: boolean }[]; parentIsole?: boolean }> = {
  "1 part": { situationMatrimoniale: "Célibataire", enfants: [] },
  "1,5 part": { situationMatrimoniale: "Célibataire", enfants: enfants(1) },
  "2 parts": { situationMatrimoniale: "Marié(e)", enfants: [] },
  "2,5 parts": { situationMatrimoniale: "Marié(e)", enfants: enfants(1) },
  "3 parts": { situationMatrimoniale: "Pacsé(e)", enfants: enfants(2) },
  "3,5 parts": { situationMatrimoniale: "Divorcé(e)", parentIsole: true, enfants: enfants(3) },
  "4 parts": { situationMatrimoniale: "Marié(e)", enfants: enfants(3) },
  "5 parts": { situationMatrimoniale: "Marié(e)", enfants: enfants(4) },
};

/* [foyer, revenu imposable, parts du quotient (plafonnement), TMI, impôt estimé] */
const CAS_FISCAUX: [string, number, number, number, number][] = [
  ["1 part", 11600, 1, 0, 0], ["1 part", 11601, 1, 11, 0], ["1 part", 25000, 1, 11, 1244],
  ["1 part", 100000, 1, 41, 24801], ["1 part", 181918, 1, 45, 58387],
  ["1,5 part", 17400, 1.5, 0, 0], ["1,5 part", 17401, 1.5, 11, 0], ["1,5 part", 25000, 1.5, 11, 317],
  ["1,5 part", 100000, 1, 41, 22994],
  ["2 parts", 23200, 2, 0, 0], ["2 parts", 23201, 2, 11, 0], ["2 parts", 100000, 2, 30, 16208],
  ["2 parts", 363835, 2, 45, 116773],
  ["2,5 parts", 29000, 2.5, 0, 0], ["2,5 parts", 29001, 2.5, 11, 0], ["2,5 parts", 100000, 2, 30, 14401],
  ["3 parts", 34800, 3, 0, 0], ["3 parts", 34801, 3, 11, 0], ["3 parts", 100000, 2, 30, 12594],
  ["3,5 parts", 40600, 3.5, 0, 0], ["3,5 parts", 40601, 3.5, 11, 0], ["3,5 parts", 100000, 1, 41, 15118],
  ["4 parts", 46400, 4, 0, 0], ["4 parts", 46401, 4, 11, 0], ["4 parts", 100000, 2, 30, 8980],
  ["4 parts", 727669, 2, 45, 273271],
  ["5 parts", 58000, 5, 0, 0], ["5 parts", 58001, 5, 11, 0], ["5 parts", 100000, 2, 30, 5366],
  ["5 parts", 909586, 2, 45, 351519],
];

describe("Fiscalité : seuils × parts du quotient, TMI, impôt estimé (1 à 5 parts)", () => {
  const reglage = (P.revenus as Record<string, unknown>).plafonnement_quotient_familial as never;
  it.each(CAS_FISCAUX)("%s, %d € : quotient à %d parts, TMI %d %%, impôt %d €", (nom, revenu, pq, tmi, impot) => {
    const fiche = situations[nom];
    const parts = partsRetenuesDeLaFiche(fiche);
    const plafonnement = plafonnementDuQuotient({ situation: fiche.situationMatrimoniale, enfants: fiche.enfants, parentIsole: Boolean(fiche.parentIsole), parts }, reglage);
    const quotient = partsDuQuotient(revenu, parts, BAREME, plafonnement);
    expect(quotient).toBe(pq);
    // Les seuils dorés : le barème × les parts du quotient.
    expect(escalierFiscal(revenu, quotient, BAREME).marches.map((m) => m.seuilHaut))
      .toEqual([11600 * pq, 29579 * pq, 84577 * pq, 181917 * pq, null]);
    expect(escalierFiscal(revenu, quotient, BAREME).tmiEstimeePct).toBe(tmi);
    expect(tmiCalculee(revenu, parts, BAREME, plafonnement)).toBe(`${tmi}%`);
    const decote = decoteDuFoyer((P.revenus as Record<string, unknown>).decote as never,
      partsDeBaseDuFoyer({ situation: fiche.situationMatrimoniale, enfants: fiche.enfants, parts }) === 2);
    expect(impotEstime(revenu, parts, BAREME, plafonnement, decote)).toBe(impot);
  });

  it("revenu 0 : pas de TMI calculée, impôt 0", () => {
    expect(tmiCalculee(0, 1, BAREME)).toBeNull();
    expect(impotEstime(0, 1, BAREME, null, null)).toBe(0);
  });
});

const SALAIRE = { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "36000" };
const CREDIT = { id: "c", type: "auto", titulaire: "personne1", mensualite: "1000" } as unknown as Credit;
const LOC = { type: "Investissement locatif", description: "T2", attribution: "personne1" };

const budget = (biens: Record<string, unknown>[]) => {
  const s = synthese(lignesDuBilan([SALAIRE] as never, biens as never), P);
  const c = syntheseCredits([CREDIT], P, { netRecurrent: s.netRecurrent, netLocatif: s.netLocatif, brutLocatif: s.brutLocatif });
  return { s, c };
};

describe("Loyers au brut : les indicateurs du budget, chiffrés à la main", () => {
  it("salaire 36 000 + réel 10 000 (frais 5 000) + crédit 1 000 €/mois", () => {
    const { s, c } = budget([{ ...LOC, loyerAnnuel: "10000", regimeFiscalLoyers: "reel", chargesDeductibles: "5000" }]);
    expect([s.netRecurrent, s.netLocatif, s.brutLocatif]).toEqual([46000, 10000, 10000]);
    expect(revenusDuFoyerCalcules(s.details)).toBe(46000);
    // 32 400 (salaire après 10 %) + 5 000 (loyers moins frais).
    expect(revenuImposableEstime(s.details, 0)).toBe(37400);
    // 6 mois de 46 000 € ; l'ancienne règle donnait 20 500 € (41 000).
    expect(precautionProposee(s.netRecurrent, 6)).toBe(23000);
    // 12 000 / 46 000 ; l'ancienne règle donnait 29,27 %.
    expect(c.tauxEndettementPct).toBeCloseTo(26.087, 3);
    // 36 000 + 10 000 x 70 % = 43 000 : inchangé.
    expect(c.tauxEndettementBancairePct).toBeCloseTo(27.907, 3);
    expect(c.capaciteResiduelleMensuelle).toBeCloseTo(254.17, 2);
  });

  it("taux de remplacement : pension 18 000 + loyers bruts 10 000 sur 46 000 = 60,87 %", () => {
    const { s } = budget([{ ...LOC, loyerAnnuel: "10000", regimeFiscalLoyers: "reel", chargesDeductibles: "5000" }]);
    const r = revenusDuFoyerALaRetraite({ details: s.details, pensions: ["18000"] });
    expect(r?.tauxRemplacementPct).toBeCloseTo(60.87, 2);
  });

  it("plafond du micro-foncier : 15 000 € pile, micro ; 15 000,01 €, réel de droit (frais du premier bien déduits)", () => {
    const pile = budget([{ ...LOC, loyerAnnuel: "7500", chargesDeductibles: "3000" }, { ...LOC, loyerAnnuel: "7500" }]);
    expect(pile.s.details.slice(1).map((d) => [d.ligne.regime, d.imposable])).toEqual([["micro_foncier", 5250], ["micro_foncier", 5250]]);
    const dessus = budget([{ ...LOC, loyerAnnuel: "7500,01", chargesDeductibles: "3000" }, { ...LOC, loyerAnnuel: "7500" }]);
    expect(dessus.s.details.slice(1).map((d) => [d.ligne.regime, Math.round(d.imposable * 100) / 100])).toEqual([["reel", 4500.01], ["reel", 7500]]);
  });

  it("60 / 40 : loyers 10 000,01 et frais 3 333 répartis au centime (6 000,01 / 4 000 ; 1 999,80 / 1 333,20)", () => {
    const { s } = budget([{
      ...LOC, loyerAnnuel: "10000,01", regimeFiscalLoyers: "reel", chargesDeductibles: "3333",
      repartition: [{ titulaire: "personne1", part: 60 }, { titulaire: "personne2", part: 40 }],
    }]);
    expect(s.details.slice(1).map((d) => [d.ligne.titulaire, d.net, d.ligne.frais_reels, Math.round(d.imposable * 100) / 100]))
      .toEqual([["personne1", 6000.01, "1999.8", 4000.21], ["personne2", 4000, "1333.2", 2666.8]]);
  });

  it("espaces insécables et décimales : 10 000,50 € et 1 234,56 € de frais en 50 / 50", () => {
    const { s } = budget([{
      ...LOC, loyerAnnuel: "10 000,50", regimeFiscalLoyers: "reel", chargesDeductibles: "1 234,56",
      repartition: [{ titulaire: "personne1", part: 50 }, { titulaire: "personne2", part: 50 }],
    }]);
    expect(s.details.slice(1).map((d) => [d.net, Math.round(d.imposable * 100) / 100])).toEqual([[5000.25, 4382.97], [5000.25, 4382.97]]);
  });

  it("loyer négatif ou non numérique : aucune ligne ; charges négatives : ignorées", () => {
    expect(budget([{ ...LOC, loyerAnnuel: "-10000", regimeFiscalLoyers: "reel", chargesDeductibles: "5000" }]).s.details).toHaveLength(1);
    expect(budget([{ ...LOC, loyerAnnuel: "environ 10000", regimeFiscalLoyers: "reel" }]).s.details).toHaveLength(1);
    const negatives = budget([{ ...LOC, loyerAnnuel: "10000", regimeFiscalLoyers: "reel", chargesDeductibles: "-5000" }]).s;
    expect(negatives.details[1].imposable).toBe(10000);
  });
});

describe("une autre charge à trois montants, dans les charges du foyer", () => {
  it("1 200 + 800,50 + 300 = 2 300,50 € ; une ligne d'avant à montant unique compte une fois", () => {
    const fiche = { autresChargesLignes: [
      { id: "a", libelle: "Cantine", montantPersonne1: "1 200", montantPersonne2: "800,50", montant: "300" },
      { id: "b", libelle: "Club", montant: "900" },
    ] };
    expect(autresChargesLignesAnnuelles(fiche)).toBe(3200.5);
    expect(chargesDuFoyer(fiche, P)).toMatchObject({ recurrentes: 3200.5, total: 3200.5 });
  });

  it("négatif, texte et espace insécable : -100 + 0 + 1 000 = 900", () => {
    expect(autresChargesLignesAnnuelles({ autresChargesLignes: [
      { id: "a", libelle: "x", montantPersonne1: "-100", montantPersonne2: "abc", montant: "1 000" },
    ] })).toBe(900);
  });
});
