/**
 * Le revenu imposable estimé, régime de
 * chaque revenu appliqué, et l'impôt estimé depuis le revenu imposable, les
 * parts et le plafonnement du quotient familial. Cas chiffrés de référence au
 * barème des revenus 2025 (paramètres du bilan) : 11 600 / 29 579 / 84 577 /
 * 181 917, plafond de 1 807 € par demi-part.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { partsDuQuotient, tmiCalculee } from "@/lib/bilan-fiscalite";
import { lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan, type TrancheBaremeIR } from "@/lib/bilan-revenus";
import { escalierFiscal } from "@/lib/escalier-fiscal";
import {
  decoteDuFoyer, deductionsEnCours, detailDuRevenuImposable, detailEnTexte, impotEstime, revenuImposableEstime,
  type ReglageDecote,
} from "@/lib/estimation-impot";
import {
  declarantsHandicapesDeLaFiche, foyerADeuxParts, partsDeBaseDuFoyer, partsRetenuesDeLaFiche, plafonnementDuQuotient,
  type FichePourParts, type ReglagePlafonnement,
} from "@/lib/parts-fiscales";

const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 }, { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 }, { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];

describe("l'impôt estimé, cas de référence", () => {
  it("célibataire, 40 000 € imposables, 1 part : 5 104 €", () => {
    // 17 979 × 11 % + 10 421 × 30 % = 1 977,69 + 3 126,30.
    expect(impotEstime(40000, 1, BAREME, null)).toBe(5104);
  });

  it("couple, 80 000 € imposables, 2 parts : 10 208 €", () => {
    expect(impotEstime(80000, 2, BAREME, null)).toBe(10208);
  });

  it("couple et deux enfants, 150 000 €, 3 parts, plafonnement actif : 27 594 €", () => {
    // 2 parts : 31 207,98 ; 3 parts : 24 311,97 ; avantage 6 896,01 > 3 614 (2 × 1 807).
    // Impôt = 31 207,98 - 3 614.
    expect(impotEstime(150000, 3, BAREME, { partsDeBase: 2, plafond: 3614 })).toBe(27594);
  });

  it("couple et deux enfants, 60 000 €, plafonnement inactif : le quotient à 3 parts", () => {
    // 3 parts : quotient 20 000, (20 000 - 11 600) × 11 % × 3 = 2 772 ; 2 parts : 4 207,98 ; avantage 1 435,98 < 3 614.
    expect(impotEstime(60000, 3, BAREME, { partsDeBase: 2, plafond: 3614 })).toBe(2772);
  });

  it("rien d'imposable, ou un revenu sous la première tranche : 0 €", () => {
    expect(impotEstime(0, 1, BAREME, null)).toBe(0);
    expect(impotEstime(11000, 1, BAREME, null)).toBe(0);
  });
});

const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
    prelevements_sociaux_derogatoires_pct: 17.2,
  },
};

describe("le revenu imposable estimé, régime de chaque revenu appliqué", () => {
  const salaire: LigneRevenu = { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "67000" };

  it("salaire à 10 %, réel = loyers - charges déductibles : 60 300 + 7 000", () => {
    const s = synthese(lignesDuBilan([salaire], [
      { description: "T2", loyerAnnuel: "15000", regimeFiscalLoyers: "reel", chargesDeductibles: "8000", attribution: "personne1" },
    ]), P);
    expect(revenuImposableEstime(s.details, 0)).toBe(67300);
  });

  it("micro-foncier à 30 %, micro-BIC à 50 %", () => {
    const s = synthese(lignesDuBilan([], [
      { description: "Studio", loyerAnnuel: "10000", regimeFiscalLoyers: "micro", attribution: "personne1" },
      { description: "Meublé", loyerAnnuel: "8000", regimeLocatif: "bic", regimeFiscalLoyers: "micro", attribution: "personne1" },
    ]), P);
    expect(revenuImposableEstime(s.details, 0)).toBe(11000);
  });

  it("les déductions en cours (versements PER) se retranchent ; les dividendes au PFU restent hors barème", () => {
    const dividendes: LigneRevenu = { id: "d", titulaire: "personne1", categorie: "rcm_dividendes", regime: "pfu", montant_net: "5000" };
    const s = synthese(lignesDuBilan([salaire, dividendes], []), P);
    expect(revenuImposableEstime(s.details, 2400)).toBe(57900);
  });

  it("sans aucun revenu saisi : pas d'estimation", () => {
    expect(revenuImposableEstime([], 0)).toBeNull();
  });

  it("une déduction échue ne compte plus", () => {
    const lignes = [
      { dispositif: "Versements PER", montant: "2 400", anneeFin: "" },
      { dispositif: "Ancien", montant: "5000", anneeFin: "2020" },
      { dispositif: "Autre", montant: "1000", anneeFin: "2026" },
    ];
    expect(deductionsEnCours(lignes, 2026)).toBe(3400);
  });
});

/* Sous le revenu imposable estimé, le détail du
   calcul. Foyer de démo reconstitué depuis ses chiffres : salaires 42 000 et
   35 800 nets (10 % : 37 800 + 32 220 = 70 020), un studio au micro-foncier
   (6 000 x 70 % = 4 200), un T3 au réel (15 000 - 10 000 de charges = 5 000),
   5 000 € de versements PER déduits : 70 020 + 9 200 - 5 000 = 74 220 €. */
describe("le détail du revenu imposable estimé", () => {
  const sansEspaces = (t: string) => t.replace(/[\xa0\u202f]/g, " ");
  const foyer = synthese(lignesDuBilan([
    { id: "s1", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "42000" },
    { id: "s2", titulaire: "personne2", categorie: "traitements_salaires", montant_net: "35800" },
  ], [
    { description: "Studio", loyerAnnuel: "6000", regimeFiscalLoyers: "micro", attribution: "personne1" },
    { description: "T3", loyerAnnuel: "15000", regimeFiscalLoyers: "reel", chargesDeductibles: "10000", attribution: "personne2" },
  ]), P, true);

  it("salaires après abattement, revenus fonciers selon le régime de chaque bien, déductions", () => {
    expect(detailDuRevenuImposable(foyer.details, 5000)).toEqual([
      { libelle: "Salaires après abattement", montant: 70020 },
      { libelle: "Revenus fonciers", montant: 9200 },
      { libelle: "Déductions", montant: -5000 },
    ]);
    expect(revenuImposableEstime(foyer.details, 5000)).toBe(74220);
  });

  it("le texte affiché, montants à l'euro, tiret simple devant les déductions", () => {
    expect(sansEspaces(detailEnTexte(detailDuRevenuImposable(foyer.details, 5000))))
      .toBe("Salaires après abattement 70 020 € · Revenus fonciers 9 200 € · Déductions -5 000 €");
  });

  it("le détail se somme au revenu imposable estimé", () => {
    const somme = detailDuRevenuImposable(foyer.details, 5000).reduce((t, d) => t + d.montant, 0);
    expect(somme).toBe(revenuImposableEstime(foyer.details, 5000));
  });

  it("au PFU, hors barème : absent du détail ; sans déduction : pas de ligne « Déductions »", () => {
    const s = synthese(lignesDuBilan([
      { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "50000" },
      { id: "d", titulaire: "personne1", categorie: "rcm_dividendes", regime: "pfu", montant_net: "5000" },
      { id: "p", titulaire: "personne1", categorie: "pensions_retraites", montant_net: "10000" },
    ], []), P);
    expect(detailDuRevenuImposable(s.details, 0).map((d) => d.libelle))
      .toEqual(["Salaires après abattement", "Pensions après abattement"]);
  });

  it("salaires aux frais réels : « Salaires après frais réels »", () => {
    const s = synthese(lignesDuBilan([
      { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "50000", abattement: "frais_reels", frais_reels: "8000" },
    ], []), P);
    expect(detailDuRevenuImposable(s.details, 0)).toEqual([{ libelle: "Salaires après frais réels", montant: 42000 }]);
  });

  it("un meublé au micro-BIC compte en bénéfices, pas en revenus fonciers", () => {
    const s = synthese(lignesDuBilan([], [
      { description: "Meublé", loyerAnnuel: "8000", regimeLocatif: "bic", regimeFiscalLoyers: "micro", attribution: "personne1" },
    ]), P);
    expect(detailDuRevenuImposable(s.details, 0)).toEqual([{ libelle: "Bénéfices (BIC, BNC, BA)", montant: 4000 }]);
  });
});

/* Le corpus partagé avec le serveur (`tools/cas_reference_bilan.json`,
   `fiscalite_estimee`) : revenu imposable estimé, parts retenues et TMI, les
   mêmes que `bilan_fiscalite` ; impôt estimé et seuils de l'escalier, écran seul. */
type CasFiscalite = {
  nom: string;
  fiche: FichePourParts & { revenus: LigneRevenu[]; dispositifsDeductions: { montant: string; anneeFin: string }[] };
  revenu_imposable: number; parts: number; tmi: number; impot_estime: number; seuils: number[];
};
const CORPUS = (JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
) as { fiscalite_estimee: { parametres_revenus: Record<string, unknown>; annee: number; cas: CasFiscalite[] } }).fiscalite_estimee;

describe("le revenu imposable, les parts et la TMI estimés, mêmes à l'écran et au serveur (corpus)", () => {
  const revenus = CORPUS.parametres_revenus;
  const parametres: ParametresBilan = { ...P, revenus: { ...P.revenus, ...(revenus as ParametresBilan["revenus"]) } };
  const bareme = revenus.bareme_ir_1_part as TrancheBaremeIR[];
  it.each(CORPUS.cas.map((c) => [c.nom, c] as const))("%s", (_nom, cas) => {
    const { fiche } = cas;
    const s = synthese(lignesDuBilan(fiche.revenus, []), parametres, foyerADeuxParts(fiche.situationMatrimoniale ?? ""));
    const revenu = revenuImposableEstime(s.details, deductionsEnCours(fiche.dispositifsDeductions, CORPUS.annee))!;
    expect(revenu).toBe(cas.revenu_imposable);
    const parts = partsRetenuesDeLaFiche(fiche);
    expect(parts).toBe(cas.parts);
    const foyer = {
      situation: fiche.situationMatrimoniale ?? "", enfants: fiche.enfants ?? [], parentIsole: Boolean(fiche.parentIsole),
      parts, declarantsHandicapes: declarantsHandicapesDeLaFiche(fiche),
    };
    const plafonnement = plafonnementDuQuotient(foyer, revenus.plafonnement_quotient_familial as ReglagePlafonnement);
    expect(tmiCalculee(revenu, parts, bareme, plafonnement)).toBe(`${cas.tmi}%`);
    // L'escalier lit la même TMI, et ses seuils.
    const { marches, tmiEstimeePct } = escalierFiscal(revenu, partsDuQuotient(revenu, parts, bareme, plafonnement), bareme);
    expect(tmiEstimeePct).toBe(cas.tmi);
    expect(marches.flatMap((m) => (m.seuilHaut === null ? [] : [Math.round(m.seuilHaut)]))).toEqual(cas.seuils);
    const decote = decoteDuFoyer(revenus.decote as ReglageDecote, partsDeBaseDuFoyer(foyer) === 2);
    expect(impotEstime(revenu, parts, bareme, plafonnement, decote)).toBe(cas.impot_estime);
  });
});
