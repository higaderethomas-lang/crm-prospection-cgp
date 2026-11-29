/**
 * Zone « bilan » : les calculs de la fiche
 * (parts, TMI, tranches, abattements, revenus du foyer, loyers, crédits,
 * capacité, complétude, âge, plafonds PER). Valeurs attendues calculées à la
 * main sur le barème 2026 (revenus 2025) et les règles écrites dans le code ou
 * le CGI. Un rouge ici est un constat, pas forcément une régression.
 */
import { describe, expect, it } from "vitest";

import { ageDepuis } from "@/lib/age";
import {
  abattementsDuFoyer, detailLigne, lignesDerivees, lignesDuBilan, netEstimeDepuisBrut, regimeParDefaut, synthese,
  type LigneRevenu, type ParametresBilan,
} from "@/lib/bilan-revenus";
import { sousPlafonnement, tmiCalculee, totalNiches } from "@/lib/bilan-fiscalite";
import { capitalRestantDu, mensualiteAmortissable, syntheseCredits, type Credit } from "@/lib/bilan-credits";
import { capitalEmpruntable } from "@/lib/credit-inverse";
import { completudeBilan, type FaitsBilan } from "@/lib/completude-bilan";
import { basesDuFoyer, repartitionParTranche } from "@/lib/impot-revenu";
import { partsFiscales } from "@/lib/parts-fiscales";
import { anneeQuiExpire, anneesAffichees, cumulPlafonds } from "@/lib/plafonds-retraite";
import { syntheseCharges } from "@/lib/synthese-charges";
import { precautionProposee } from "@/lib/bilan-precaution";

const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 },
  { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 },
  { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];

/* Les défauts du serveur (`services/parametres_bilan.DEFAUTS`), millésime 2026. */
const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5, taux_reference_20_ans_pct: 3.5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    pensions_retraites: { abattement_pct: 10, plancher_euros: 454, plafond_euros: 4439 },
    micro_bnc: { abattement_pct: 34, plancher_euros: 305 },
    micro_bic_vente: { abattement_pct: 71, plancher_euros: 305 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
    micro_bic_tourisme_classe: { abattement_pct: 50, plancher_euros: 305 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    micro_ba: { abattement_pct: 87, plancher_euros: 0 },
    dividendes_bareme: { abattement_pct: 40, plancher_euros: 0 },
    prelevements_sociaux_pct: 18.6,
    prelevements_sociaux_derogatoires_pct: 17.2,
    cotisations_salariales_pct: 22,
    prelevements_pensions_pct: 9.1,
    mois_epargne_precaution: 6,
    bareme_ir_1_part: BAREME,
  },
};

let n = 0;
const ligne = (extra: Partial<LigneRevenu>): LigneRevenu => ({
  id: `l${(n += 1)}`, titulaire: "personne1", categorie: "traitements_salaires", abattement: "auto", ...extra,
});
const enfant = (extra: Record<string, unknown> = {}) => ({ aCharge: true, lien: "enfant" as const, ...extra });

/* ------------------------------------------------------------------ parts */
describe("parts fiscales (CGI art. 194, 195)", () => {
  const cas: [string, string, ReturnType<typeof enfant>[], boolean, number, number][] = [
    // libellé, situation, enfants, parent isolé, déclarants handicapés, attendu
    ["célibataire seul", "Célibataire", [], false, 0, 1],
    ["marié sans enfant", "Marié(e)", [], false, 0, 2],
    ["pacsé sans enfant", "Pacsé(e)", [], false, 0, 2],
    ["remarié sans enfant", "Remarié(e)", [], false, 0, 2],
    ["union libre sans enfant", "Union libre", [], false, 0, 1],
    ["marié 1 enfant", "Marié(e)", [enfant()], false, 0, 2.5],
    ["marié 2 enfants", "Marié(e)", [enfant(), enfant()], false, 0, 3],
    ["marié 3 enfants", "Marié(e)", [enfant(), enfant(), enfant()], false, 0, 4],
    ["marié 4 enfants", "Marié(e)", [enfant(), enfant(), enfant(), enfant()], false, 0, 5],
    ["divorcé 1 enfant, parent isolé", "Divorcé(e)", [enfant()], true, 0, 2],
    ["divorcé 2 enfants, parent isolé", "Divorcé(e)", [enfant(), enfant()], true, 0, 2.5],
    ["célibataire 3 enfants, parent isolé", "Célibataire", [enfant(), enfant(), enfant()], true, 0, 3.5],
    ["divorcé 1 enfant sans case T", "Divorcé(e)", [enfant()], false, 0, 1.5],
    ["veuf sans enfant", "Veuf(ve)", [], false, 0, 1],
    ["veuf 1 enfant", "Veuf(ve)", [enfant()], false, 0, 2.5],
    ["veuf 1 enfant, case parent isolé cochée", "Veuf(ve)", [enfant()], true, 0, 2.5],
    ["veuf 3 enfants", "Veuf(ve)", [enfant(), enfant(), enfant()], false, 0, 4],
    ["marié 1 enfant handicapé", "Marié(e)", [enfant({ handicap: true })], false, 0, 3],
    ["marié, deux déclarants invalides", "Marié(e)", [], false, 2, 3],
    ["célibataire invalide", "Célibataire", [], false, 1, 1.5],
    ["enfant non à charge ignoré", "Marié(e)", [enfant({ aCharge: false })], false, 0, 2],
    ["divorcé 1 enfant en garde alternée sans case T", "Divorcé(e)", [enfant({ gardeAlternee: true })], false, 0, 1.25],
    /* CGI art. 194 I : la majoration de parent isolé vaut 0,25 quand les seuls
       enfants sont en résidence alternée. */
    ["divorcé 1 enfant en garde alternée, parent isolé", "Divorcé(e)", [enfant({ gardeAlternee: true })], true, 0, 1.5],
    /* CGI art. 194 I : les enfants à charge exclusive se comptent en priorité :
       2 exclusifs (0,5 + 0,5) puis l'alterné au 3e rang (1 / 2 = 0,5). */
    ["1 alterné saisi en premier + 2 exclusifs", "Marié(e)", [enfant({ gardeAlternee: true }), enfant(), enfant()], false, 0, 3.5],
    /* CGI art. 195 : la demi-part de l'enfant invalide en résidence alternée est réduite de moitié. */
    ["divorcé 1 enfant handicapé en garde alternée", "Divorcé(e)", [enfant({ gardeAlternee: true, handicap: true })], false, 0, 1.5],
  ];
  it.each(cas)("%s", (_l, situation, enfants, parentIsole, declarantsHandicapes, attendu) => {
    expect(partsFiscales({ situation, enfants, parentIsole, declarantsHandicapes })).toBe(attendu);
  });
});

/* -------------------------------------------------------------------- TMI */
describe("TMI calculée (barème 2026)", () => {
  const cas: [number, number, string | null][] = [
    [11600, 1, "0%"], [11601, 1, "11%"], [29579, 1, "11%"], [29580, 1, "30%"],
    [84577, 1, "30%"], [84578, 1, "41%"], [181917, 1, "41%"], [181918, 1, "45%"],
    [60000, 2, "30%"], [59158, 2, "11%"], [100000, 3, "30%"], [1e9, 1, "45%"],
    [23200, 2, "0%"], [0, 2, null], [-5000, 1, null], [20000, 0, "11%"],
  ];
  it.each(cas)("revenu %d, %d parts -> %s", (revenu, parts, attendu) => {
    expect(tmiCalculee(revenu, parts, BAREME)).toBe(attendu);
  });
  it("sans barème, aucune TMI", () => expect(tmiCalculee(50000, 1, [])).toBeNull());
});

describe("répartition par tranche", () => {
  const cas: [number, number, number[]][] = [
    [50000, 1, [11600, 17979, 20421, 0, 0]],
    [100000, 2, [23200, 35958, 40842, 0, 0]],
    [200000, 1, [11600, 17979, 54998, 97340, 18083]],
    [0, 1, [0, 0, 0, 0, 0]],
    [-100, 1, [0, 0, 0, 0, 0]],
  ];
  it.each(cas)("revenu %d à %d parts", (revenu, parts, attendu) => {
    const montants = repartitionParTranche(revenu, parts, BAREME).map((t) => Math.round(t.montant));
    expect(montants).toEqual(attendu);
    expect(montants.reduce((s, m) => s + m, 0)).toBe(Math.max(revenu, 0));
  });
});

/* ------------------------------------------------------------ abattements */
describe("abattements de 10 % (salaires, pensions)", () => {
  const seul = (l: LigneRevenu) => abattementsDuFoyer([l], P)[0];
  const cas: [string, LigneRevenu, number, number][] = [
    ["salaire net 30 000", ligne({ montant_net: "30000" }), 3000, 27000],
    ["salaire net 4 000, plancher 509", ligne({ montant_net: "4000" }), 509, 3491],
    ["salaire net 300, plancher borné au revenu", ligne({ montant_net: "300" }), 300, 0],
    ["salaire net 200 000, plafond 14 555", ligne({ montant_net: "200000" }), 14555, 185445],
    ["salaire brut 45 000 seul, net estimé 35 100", ligne({ montant_brut: "45000" }), 3510, 31590],
    ["salaire 50 000 aux frais réels 8 000", ligne({ montant_net: "50000", abattement: "frais_reels", frais_reels: "8000" }), 8000, 42000],
    ["frais réels supérieurs au revenu", ligne({ montant_net: "50000", abattement: "frais_reels", frais_reels: "60000" }), 50000, 0],
    ["salaire nul", ligne({ montant_net: "0" }), 0, 0],
    ["salaire vide", ligne({}), 0, 0],
    ["pension 3 000, plancher 454", ligne({ categorie: "pensions_retraites", montant_net: "3000" }), 454, 2546],
    ["pension brute 20 000, net estimé 18 180", ligne({ categorie: "pensions_retraites", montant_brut: "20000" }), 1818, 16362],
    ["pension 60 000, plafond 4 439", ligne({ categorie: "pensions_retraites", montant_net: "60000" }), 4439, 55561],
    ["gérance 40 000 au forfait des salaires", ligne({ categorie: "remuneration_gerance", montant_net: "40000" }), 4000, 36000],
  ];
  it.each(cas)("%s", (_l, l, abatt, imposable) => {
    const r = seul(l);
    expect(r.montant).toBeCloseTo(abatt, 2);
    expect(r.base_imposable).toBeCloseTo(imposable, 2);
  });

  it("deux salaires du même titulaire : un seul plafond, au prorata", () => {
    const r = abattementsDuFoyer([ligne({ montant_net: "100000" }), ligne({ montant_net: "80000" })], P);
    expect(r[0].montant).toBeCloseTo(8086.11, 2);
    expect(r[1].montant).toBeCloseTo(6468.89, 2);
  });
  it("deux titulaires : deux plafonds", () => {
    const r = abattementsDuFoyer([ligne({ montant_net: "100000" }), ligne({ titulaire: "personne2", montant_net: "100000" })], P);
    expect(r[0].montant + r[1].montant).toBeCloseTo(20000, 2);
  });
  it("pensions du couple : plafond de 4 439 par foyer", () => {
    const r = abattementsDuFoyer([
      ligne({ categorie: "pensions_retraites", montant_net: "30000" }),
      ligne({ categorie: "pensions_retraites", titulaire: "personne2", montant_net: "30000" }),
    ], P);
    expect(r[0].montant).toBeCloseTo(2219.5, 2);
    expect(r[1].base_imposable).toBeCloseTo(27780.5, 2);
  });
  it("pensions : plancher par pensionné puis plafond du foyer au prorata", () => {
    const r = abattementsDuFoyer([
      ligne({ categorie: "pensions_retraites", montant_net: "3000" }),
      ligne({ categorie: "pensions_retraites", titulaire: "personne2", montant_net: "60000" }),
    ], P);
    expect(r[0].montant).toBeCloseTo(312.26, 2);
    expect(r[1].montant).toBeCloseTo(4126.74, 2);
  });
});

describe("abattements micro et PFU", () => {
  const cas: [string, LigneRevenu, number, number][] = [
    ["BNC micro 50 000", ligne({ categorie: "bnc", regime: "micro_bnc", montant_net: "50000" }), 17000, 33000],
    ["BNC micro 600, plancher 305", ligne({ categorie: "bnc", regime: "micro_bnc", montant_net: "600" }), 305, 295],
    ["BNC micro 200, plancher borné", ligne({ categorie: "bnc", regime: "micro_bnc", montant_net: "200" }), 200, 0],
    ["BNC au réel 120 000", ligne({ categorie: "bnc", regime: "reel", montant_net: "120000" }), 0, 120000],
    ["BIC micro vente 100 000", ligne({ categorie: "bic", regime: "micro_bic", sous_type: "vente", montant_net: "100000" }), 71000, 29000],
    ["BIC micro service 40 000", ligne({ categorie: "bic", regime: "micro_bic", montant_net: "40000" }), 20000, 20000],
    ["foncier micro 10 000", ligne({ categorie: "fonciers", regime: "micro_foncier", montant_net: "10000" }), 3000, 7000],
    ["BA micro 50 000", ligne({ categorie: "ba", regime: "micro_ba", montant_net: "50000" }), 43500, 6500],
    ["dividendes au barème 10 000", ligne({ categorie: "rcm_dividendes", regime: "bareme", montant_net: "10000" }), 4000, 6000],
    ["dividendes au PFU 10 000", ligne({ categorie: "rcm_dividendes", regime: "pfu", montant_net: "10000" }), 0, 10000],
  ];
  it.each(cas)("%s", (_l, l, abatt, imposable) => {
    const r = abattementsDuFoyer([l], P)[0];
    expect(r.montant).toBeCloseTo(abatt, 2);
    expect(r.base_imposable).toBeCloseTo(imposable, 2);
  });
});

describe("régime par défaut (seuils 2026)", () => {
  const cas: [string, number, string | null][] = [
    ["bnc", 77700, "micro_bnc"], ["bnc", 77701, "reel"], ["bic", 77700, "micro_bic"],
    ["fonciers", 15000, "micro_foncier"], ["fonciers", 15001, "reel"], ["ba", 120000, "micro_ba"],
    ["rcm_dividendes", 5000, "pfu"], ["plus_values", 5000, "pfu"], ["traitements_salaires", 5000, null],
  ];
  it.each(cas)("%s %d -> %s", (categorie, montant, attendu) => {
    expect(regimeParDefaut(categorie, montant)).toBe(attendu);
  });
});

describe("net estimé depuis le brut", () => {
  const cas: [string, number, number][] = [
    ["traitements_salaires", 45000, 35100], ["pensions_retraites", 20000, 18180],
    // Plus de prélèvements sociaux retirés d'un foncier.
    ["fonciers", 10000, 10000], ["rcm_dividendes", 10000, 8140], ["bnc", 50000, 50000], ["bic", 0, 0],
  ];
  it.each(cas)("%s brut %d -> %d", (categorie, brut, net) => {
    expect(netEstimeDepuisBrut(brut, categorie, P)).toBeCloseTo(net, 2);
  });
});

/* ------------------------------------------------------- revenus du foyer */
describe("bases de l'impôt du foyer", () => {
  const details = (lignes: LigneRevenu[]) => synthese(lignes, P).details;
  it("salaire au barème, dividendes au PFU", () => {
    const d = details([ligne({ montant_net: "30000" }), ligne({ categorie: "rcm_dividendes", montant_net: "10000" })]);
    const b = basesDuFoyer({ details: d, rfrHistorique: 0 });
    expect(b.baremeBase).toBeCloseTo(27000, 2);
    expect(b.pfuBase).toBeCloseTo(10000, 2);
  });
  it("sans ligne, le RFR historique, sans déductions à retirer", () => {
    const b = basesDuFoyer({ details: [], rfrHistorique: 42000 });
    expect(b).toEqual({ baremeBase: 42000, pfuBase: 0, avantDeductions: false });
  });
});

describe("synthèse des revenus par personne et foyer", () => {
  const lignes = [
    ligne({ montant_net: "40000" }),
    ligne({ titulaire: "personne2", categorie: "bnc", regime: "micro_bnc", montant_net: "30000" }),
    ...lignesDerivees([{ type: "Appartement", loyerAnnuel: "12000" }]),
  ];
  const s = synthese(lignes, P);
  it("personne 1 : net 40 000, imposable 36 000", () => {
    expect(s.parTitulaire.personne1.net).toBeCloseTo(40000, 2);
    expect(s.parTitulaire.personne1.imposable).toBeCloseTo(36000, 2);
  });
  it("personne 2 : imposable 19 800", () => expect(s.parTitulaire.personne2.imposable).toBeCloseTo(19800, 2));
  /* Un loyer remonté d'un bien au micro vaut ses
     loyers en net avant impôt et avant abattement (plus de taux de passage). */
  it("loyer du bien : net 12 000, imposable 8 400 (micro-foncier)", () => {
    expect(s.parTitulaire.foyer.net).toBeCloseTo(12000, 2);
    expect(s.parTitulaire.foyer.imposable).toBeCloseTo(8400, 2);
  });
  it("net récurrent, net et brut locatifs", () => {
    expect(s.netRecurrent).toBeCloseTo(82000, 2);
    expect(s.netLocatif).toBeCloseTo(12000, 2);
    expect(s.brutLocatif).toBeCloseTo(12000, 2);
  });
  it("une plus-value n'est pas récurrente", () => {
    const d = detailLigne(ligne({ categorie: "plus_values", montant_net: "5000" }), P);
    expect(d.recurrent).toBe(false);
  });
});

describe("loyers dérivés des biens", () => {
  it("loyer mensuel 1 000 -> 12 000 annuels", () => {
    expect(lignesDerivees([{ loyerMensuel: "1000" }])[0].montant_brut).toBe("12000");
  });
  it("répartition 70 / 30 entre les deux personnes", () => {
    const l = lignesDerivees([{ loyerAnnuel: "10000", repartition: [{ titulaire: "personne1", part: 70 }, { titulaire: "personne2", part: 30 }] }]);
    expect(l.map((x) => [x.titulaire, x.montant_brut])).toEqual([["personne1", "7000"], ["personne2", "3000"]]);
  });
  /* 500,125 € chacun s'arrondissait 500,13 à l'écran
     (1 000,26 €) et 500,12 à l'imprimé (1 000,24 €). Plus fort reste au
     centime, mêmes chiffres que `bilan_revenus.lignes_derivees`. */
  it("1 000,25 € en 50 / 50 se répartit au centime, 500,13 + 500,12, comme à l'imprimé", () => {
    const l = lignesDerivees([{ loyerAnnuel: "1000.25", regimeFiscalLoyers: "reel", chargesDeductibles: "100.01",
      repartition: [{ titulaire: "personne1", part: 50 }, { titulaire: "personne2", part: 50 }] }]);
    expect(l.map((x) => x.montant_brut)).toEqual(["500.13", "500.12"]);
    expect(l.map((x) => x.frais_reels)).toEqual(["50.01", "50"]);
  });
  it("répartition qui ne fait pas 100 % : une ligne au foyer", () => {
    const l = lignesDerivees([{ loyerAnnuel: "10000", repartition: [{ titulaire: "personne1", part: 70 }, { titulaire: "personne2", part: 20 }] }]);
    expect(l).toHaveLength(1);
    expect(l[0].titulaire).toBe("foyer");
  });
  it("aucun loyer, aucune ligne", () => expect(lignesDerivees([{ loyerAnnuel: "0" }])).toHaveLength(0));
  /* CGI art. 32 : le micro-foncier s'apprécie sur le TOTAL des revenus fonciers
     bruts du foyer (15 000 €). Deux biens de 10 000 € en sortent. */
  it("deux biens de 10 000 € sans régime choisi : le foyer dépasse le seuil du micro-foncier", () => {
    const l = lignesDerivees([{ loyerAnnuel: "10000" }, { loyerAnnuel: "10000" }]);
    expect(l.map((x) => x.regime)).toEqual(["reel", "reel"]);
  });
  /* V1-03 : les revenus fonciers saisis dans Revenus (parts de SCPI) comptent
     dans le total du foyer. Un bien à 10 000 € et une SCPI à 10 000 € font
     20 000 € : le bien sort du micro-foncier. */
  it("bien à 10 000 € et SCPI saisie à 10 000 € : le bien passe au réel", () => {
    const scpi = { id: "s", origine: "saisie", categorie: "fonciers", titulaire: "foyer", montant_net: "10000" } as LigneRevenu;
    expect(lignesDerivees([{ loyerAnnuel: "10000" }], [scpi]).map((x) => x.regime)).toEqual(["reel"]);
    const toutes = lignesDuBilan([scpi], [{ loyerAnnuel: "10000" }]);
    expect(toutes.find((x) => x.origine === "bien_locatif")?.regime).toBe("reel");
  });
  it("une ligne qui remplace le loyer du bien ne le compte pas deux fois", () => {
    const detachee = {
      id: "d", origine: "saisie", categorie: "fonciers", titulaire: "foyer", montant_brut: "10000", remplace: "bien:1:loyer",
    } as LigneRevenu;
    const l = lignesDerivees([{ loyerAnnuel: "4000" }, { loyerAnnuel: "10000" }], [detachee]);
    expect(l[0].regime).toBe("micro_foncier");
  });
});

/* ---------------------------------------------------------------- crédits */
describe("crédits, endettement, capacité", () => {
  it("mensualité 200 000 € à 3 % sur 20 ans = 1 109,20", () => {
    expect(mensualiteAmortissable(200000, 0.03 / 12, 240)).toBeCloseTo(1109.2, 1);
  });
  it("taux zéro : parts égales", () => expect(mensualiteAmortissable(12000, 0, 24)).toBe(500));
  it("capital nul : zéro", () => expect(mensualiteAmortissable(0, 0.0025, 240)).toBe(0));
  it("CRD après 120 échéances = 114 870,20", () => {
    expect(capitalRestantDu(200000, 0.03 / 12, 240, 120)).toBeCloseTo(114870.2, 1);
  });
  it("CRD au-delà de la durée : zéro", () => expect(capitalRestantDu(200000, 0.0025, 240, 300)).toBeCloseTo(0, 6));

  const c = (extra: Partial<Credit>): Credit => ({ id: `c${(n += 1)}`, type: "consommation", titulaire: "foyer", ...extra });
  const AU = new Date(2026, 10, 17);
  it("1 000 €/mois sur 4 000 €/mois de revenus : 25 %, capacité 400", () => {
    const s = syntheseCredits([c({ mensualite: "1000" })], P, { netRecurrent: 48000, netLocatif: 0 }, AU);
    expect(s.tauxEndettementPct).toBeCloseTo(25, 6);
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(400, 6);
  });
  it("loyers bruts pondérés à 70 % dans le taux bancaire", () => {
    const s = syntheseCredits([c({ mensualite: "1500" })], P, { netRecurrent: 60000, netLocatif: 9936, brutLocatif: 12000 }, AU);
    expect(s.tauxEndettementBancairePct).toBeCloseTo((1500 / 4872) * 100, 6);
  });
  it("pension versée de 6 000 €/an : +500 de charges bancaires", () => {
    const s = syntheseCredits([c({ mensualite: "1000" })], P, { netRecurrent: 48000, netLocatif: 0, pensionsVersees: 6000 }, AU);
    expect(s.tauxEndettementBancairePct).toBeCloseTo(37.5, 6);
    expect(s.capaciteResiduelleMensuelle).toBeCloseTo(-100, 6);
  });
  it("échéance trimestrielle de 3 000 = 1 000 par mois", () => {
    const s = syntheseCredits([c({ mensualite: "3000", periodicite: "trimestrielle" })], P, { netRecurrent: 48000, netLocatif: 0 }, AU);
    expect(s.mensualitesTotales).toBeCloseTo(1000, 6);
  });
  it("crédit terminé : hors mensualités", () => {
    const s = syntheseCredits([c({ mensualite: "1000", date_fin: "2025-01-01" })], P, { netRecurrent: 48000, netLocatif: 0 }, AU);
    expect(s.mensualitesTotales).toBe(0);
  });
  it("sans revenu : pas de taux", () => {
    const s = syntheseCredits([c({ mensualite: "1000" })], P, { netRecurrent: 0, netLocatif: 0 }, AU);
    expect(s.tauxEndettementPct).toBeNull();
    expect(s.capaciteResiduelleMensuelle).toBeNull();
  });
  it("capacité d'emprunt 400 €/mois à 3,5 % sur 20 ans = 68 970", () => {
    expect(capitalEmpruntable(400, 3.5, 20)).toBeCloseTo(68970.31, 1);
  });
  it("capacité négative : rien d'empruntable", () => expect(capitalEmpruntable(-100, 3.5, 20)).toBe(0));
});

/* ------------------------------------------------- charges et précaution */
describe("charges et précaution", () => {
  it("total des charges = récurrentes (taxes foncières comprises) + emprunts + IR + IFI + CEHR", () => {
    expect(syntheseCharges({ recurrentes: 12000, emprunts: 2000, taxesFoncieres: 1000, impotRevenu: 5000, ifi: 2000, cehr: 1000 }).total).toBe(23000);
  });
  // Le net récurrent du scénario B1 vaut 82 000 (loyer du bien à 12 000).
  it("précaution proposée : 6 mois de 82 000 € = 41 000", () => expect(precautionProposee(82000, 6)).toBe(41000));
  it("sans revenu, aucune précaution proposée", () => expect(precautionProposee(0, 6)).toBeNull());
});

/* ------------------------------------------------------------ fiscalité */
describe("niches et plafonds PER", () => {
  const AU = new Date(2026, 10, 17);
  it("niches : un dispositif échu ne compte plus, l'emploi à domicile à moitié", () => {
    expect(totalNiches([
      { dispositif: "Pinel", montant: "3000", anneeFin: "2025" },
      { dispositif: "Pinel", montant: "2000", anneeFin: "2027" },
    ], 2000, Number, 2026)).toBe(3000);
  });
  it("dons et Malraux hors plafonnement", () => {
    expect(sousPlafonnement([
      { dispositif: "Dons", montant: "500", anneeFin: "" }, { dispositif: "Malraux", montant: "9000", anneeFin: "" },
      { dispositif: "Girardin", montant: "4000", anneeFin: "" },
    ]).map((l) => l.dispositif)).toEqual(["Girardin"]);
  });
  it("les quatre années affichées en 2026", () => expect(anneesAffichees(AU)).toEqual(["2026", "2025", "2024", "2023"]));
  it("cumul des quatre années, la cinquième ignorée", () => {
    expect(cumulPlafonds({ 2026: "4000", 2025: "3500", 2024: "", 2023: "1000", 2022: "9999" }, Number, AU)).toBe(8500);
  });
  it("l'année qui expire : 2023 quand elle porte un montant", () => {
    expect(anneeQuiExpire({ 2023: "1000" }, Number, AU)).toBe("2023");
    expect(anneeQuiExpire({ 2024: "1000" }, Number, AU)).toBeNull();
  });
});

/* ----------------------------------------------------------------- âge */
describe("âge calculé", () => {
  const AU = new Date(2026, 10, 17);
  const cas: [string, number | null][] = [
    ["15/11/1980", 46], ["17/11/1980", 46], ["18/11/1980", 45], ["1980-11-18", 45], ["1980", 46],
    ["31/02/1980", null], ["", null], ["01/01/2030", null], ["01/01/1900", null], ["17/11/2026", 0],
  ];
  it.each(cas)("%s -> %s", (saisie, attendu) => expect(ageDepuis(saisie, AU)).toBe(attendu));
  it("né un 29 février : 25 ans le 28/02/2026, 26 le 01/03/2026", () => {
    expect(ageDepuis("29/02/2000", new Date(2026, 1, 28))).toBe(25);
    expect(ageDepuis("29/02/2000", new Date(2026, 2, 1))).toBe(26);
  });
});

/* ------------------------------------------------------------ complétude */
describe("complétude du bilan", () => {
  const complet: FaitsBilan = {
    personne: {
      civilite: "M.", nom: "BOUVIER", prenom: "Wilfrid", dateNaissance: "1980-01-01", lieuNaissance: "Lyon",
      telephone: "0600000000", email: "w@exemple.test", statutPro: "Salarié", profession: "Investisseur",
    },
    adresse: { adresse: "1 rue", codePostal: "75001", ville: "Paris" },
    situationMatrimoniale: "Célibataire",
    nbBiens: 1, nbPlacementsInvestis: 1, nbEpargneRetraite: 0, nbSocietes: 0,
    tmi: "30%", impotRevenu: "5000", capaciteEpargne: true, nbObjectifs: 1,
    blocsSansObjet: [],
  };
  it("tout rempli : 100 %", () => expect(completudeBilan(complet).global).toBe(100));
  /* Immobilier et Supports financiers ne comptent plus,
     15 exigences : 11 d'état civil, 2 de fiscalité, 2 d'objectifs. */
  it("sans TMI : 14 / 15 = 93 %, fiscalité 50 %", () => {
    const r = completudeBilan({ ...complet, tmi: "" });
    expect(r.global).toBe(93);
    // TMI et impôt (« Revenus du foyer » n'est plus exigé).
    expect(r.parSection.fiscalite).toBe(50);
  });
  it("marié sans régime : manque le régime", () => {
    const r = completudeBilan({ ...complet, situationMatrimoniale: "Marié(e)" });
    expect(r.manquants.map((m) => m.cle)).toEqual(["regimeMatrimonial"]);
  });
  it("pacsé sans régime : manque le régime", () => {
    expect(completudeBilan({ ...complet, situationMatrimoniale: "Pacsé(e)" }).manquants).toHaveLength(1);
  });
  it("divorcé, union libre : pas de régime exigé", () => {
    expect(completudeBilan({ ...complet, situationMatrimoniale: "Divorcé(e)" }).global).toBe(100);
    expect(completudeBilan({ ...complet, situationMatrimoniale: "Union libre" }).global).toBe(100);
  });
  it("seconde personne sans nom : manque nom2", () => {
    const r = completudeBilan({ ...complet, personne2: { civilite: "Mme", prenom: "Agathe", dateNaissance: "1982-01-01" } });
    expect(r.manquants.map((m) => m.cle)).toEqual(["nom2"]);
  });
  it("blocs vides validés par « Aucun » d'avant : toujours 100 %", () => {
    expect(completudeBilan({ ...complet, nbBiens: 0, nbPlacementsInvestis: 0, blocsSansObjet: ["immobilier", "placementsInvestis"] }).global).toBe(100);
  });
  it("bloc immobilier vide, rien de coché : rien ne manque", () => {
    expect(completudeBilan({ ...complet, nbBiens: 0 }).manquants).toEqual([]);
  });
  it("champs en espaces : vides", () => {
    expect(completudeBilan({ ...complet, personne: { ...complet.personne, nom: "   " } }).manquants.map((m) => m.cle)).toEqual(["nom"]);
  });
  it("fiche vide : Charges et Revenus à 100 %, le reste à 0 %", () => {
    const r = completudeBilan({
      personne: {}, adresse: {}, situationMatrimoniale: "", nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0,
      nbSocietes: 0, tmi: "", impotRevenu: "", capaciteEpargne: false, nbObjectifs: 0, blocsSansObjet: [],
    });
    expect(r.global).toBe(0);
    expect(r.parSection.revenus).toBe(100);
    expect(r.parSection.charges).toBe(100);
  });
});
