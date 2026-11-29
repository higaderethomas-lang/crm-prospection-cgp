/**
 * Zone « foyers » : cas limites du bilan sur des foyers variés. Couples aux revenus
 * très inégaux, veuf ou veuve, invalidité, enfants majeurs rattachés, enfant
 * né dans l'année, personne à charge sous le toit, dirigeant TNS (art. 62,
 * dividendes), BIC commercial, LMNP et LMP, retraités (plancher par pensionné,
 * plafond du foyer), hauts revenus (plafonnement du quotient familial), PFU,
 * prélèvements sociaux, plafonds PER, nombres extrêmes.
 *
 * Valeurs attendues calculées à la main sur le barème 2026 (revenus 2025) et
 * les règles écrites dans le code ou le CGI. Un rouge ici est un constat,
 * pas forcément une régression.
 */
import { describe, expect, it } from "vitest";

import {
  abattementsDuFoyer, synthese, type LigneRevenu, type ParametresBilan,
} from "@/lib/bilan-revenus";
import { tmiCalculee } from "@/lib/bilan-fiscalite";
import { montantEnNombre } from "@/lib/formats";
import {
  basesDuFoyer, repartitionParTranche, revenusDuFoyerCalcules, separerPfu,
} from "@/lib/impot-revenu";
import { partsFiscales, plafonnementDuQuotient } from "@/lib/parts-fiscales";
import { anneeQuiExpire, cumulPlafonds } from "@/lib/plafonds-retraite";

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
  id: `b2-${(n += 1)}`, titulaire: "personne1", categorie: "traitements_salaires", abattement: "auto", ...extra,
});
const enfant = (extra: Record<string, unknown> = {}) => ({ aCharge: true, lien: "enfant" as const, ...extra });

/* ------------------------------------------------------------------ parts */
describe("parts fiscales, foyers variés (CGI art. 194, 195)", () => {
  const cas: [string, string, ReturnType<typeof enfant>[], boolean, number, number][] = [
    // libellé, situation, enfants, parent isolé, déclarants invalides, attendu
    ["veuf 1 enfant, déclarant invalide", "Veuf(ve)", [enfant()], false, 1, 3],
    ["veuve 2 enfants dont 1 invalide", "Veuf(ve)", [enfant(), enfant({ handicap: true })], false, 0, 3.5],
    ["veuf 1 enfant en résidence alternée", "Veuf(ve)", [enfant({ gardeAlternee: true })], false, 0, 2.25],
    ["veuf 1 exclusif + 1 alterné", "Veuf(ve)", [enfant({ gardeAlternee: true }), enfant()], false, 0, 2.75],
    ["veuf invalide sans enfant", "Veuf(ve)", [], false, 1, 1.5],
    ["pacsés, 1 exclusif + 1 invalide alterné", "Pacsé(e)", [enfant(), enfant({ gardeAlternee: true, handicap: true })], false, 0, 3],
    ["parent isolé invalide, 1 enfant", "Divorcé(e)", [enfant()], true, 1, 2.5],
    ["mariés, 1 majeur étudiant rattaché + 1 né dans l'année", "Marié(e)", [enfant({ anneeNaissance: "2004" }), enfant({ anneeNaissance: "2026" })], false, 0, 3],
    ["mariés 5 enfants", "Marié(e)", [enfant(), enfant(), enfant(), enfant(), enfant()], false, 0, 6],
    ["mariés, 1 exclusif + 2 alternés", "Marié(e)", [enfant({ gardeAlternee: true }), enfant(), enfant({ gardeAlternee: true })], false, 0, 3.25],
    ["mariés tous deux invalides + 1 enfant invalide", "Marié(e)", [enfant({ handicap: true })], false, 2, 4],
    ["pacsés, un seul déclarant invalide", "Pacsé(e)", [], false, 1, 2.5],
    ["parent isolé dont l'enfant majeur n'est plus à charge", "Divorcé(e)", [enfant({ aCharge: false })], true, 0, 1],
    ["mariés, enfant invalide non à charge : rien", "Marié(e)", [enfant({ aCharge: false, handicap: true })], false, 0, 2],
  ];
  it.each(cas)("%s", (_l, situation, enfants, parentIsole, declarantsHandicapes, attendu) => {
    expect(partsFiscales({ situation, enfants, parentIsole, declarantsHandicapes })).toBe(attendu);
  });
  /* CGI art. 196 A bis : une personne titulaire de la carte d'invalidité qui
     vit sous le toit du contribuable est à sa charge (une demi-part, plus la
     demi-part d'invalidité, art. 195). Le code ne le prévoit pas ;
     `parts-fiscales.test.ts` fixe « ignore les autres proches ». */
  it.todo("question ouverte : une personne « autre » à charge cochée handicap compte-t-elle une demi-part (célibataire + personne invalide sous son toit : 2 parts) ?");
});

/* ---------------------------------------- TMI et plafonnement du quotient */
/* CGI art. 197-2 : l'avantage d'une demi-part au-delà de 2 parts (couple) ou
 * d'une part (personne seule) est plafonné à 1 807 € (revenus 2025), 4 262 €
 * pour la part du premier enfant d'un parent isolé. Quand le plafond joue,
 * l'impôt se calcule à 2 parts (ou 1) moins le plafond : le dernier euro est
 * taxé à la tranche du quotient SANS les demi-parts, c'est la TMI réelle. */
describe("TMI des hauts revenus avec enfants (plafonnement du quotient familial)", () => {
  /* Le réglage des paramètres du bilan (`revenus.plafonnement_quotient_familial`). */
  const REGLAGE = { demi_part_euros: 1807, parent_isole_euros: 4262, veuf_euros: 2011, invalidite_euros: 1801 };
  const enfants = (n: number) => Array.from({ length: n }, () => enfant());
  const cas: [string, number, string, number, boolean, number, string][] = [
    // libellé, revenu, situation, enfants, parent isolé, parts, attendu
    // Mariés 3 enfants, 300 000 € : 4 parts, quotient 75 000 (30 %) ; impôt à
    // 2 parts 90 601 €, à 4 parts 62 416 €, avantage 28 185 > 4 x 1 807 :
    // plafonné, le dernier euro est à 41 % (quotient 150 000 à 2 parts).
    ["mariés 3 enfants, 300 000 €", 300000, "Marié(e)", 3, false, 4, "41%"],
    // Mariés 2 enfants, 200 000 € : avantage 10 289 > 2 x 1 807 -> 41 %.
    ["mariés 2 enfants, 200 000 €", 200000, "Marié(e)", 2, false, 3, "41%"],
    // Parent isolé 1 enfant, 100 000 € : impôt à 1 part 24 801 €, à 2 parts
    // 16 208 €, avantage 8 593 > 4 262 -> 41 % (quotient 100 000 à 1 part).
    ["parent isolé 1 enfant, 100 000 €", 100000, "Divorcé(e)", 1, true, 2, "41%"],
    // Témoins : plafond qui ne joue pas.
    ["mariés 2 enfants, 100 000 € (pas de plafonnement)", 100000, "Marié(e)", 2, false, 3, "30%"],
    ["mariés 1 enfant, 60 000 € (avantage 798 < 1 807)", 60000, "Marié(e)", 1, false, 2.5, "11%"],
    // Parent isolé 1 enfant, 44 000 € : avantage 4 016 < 4 262 -> 11 % ; le
    // plafond de droit commun (2 x 1 807 = 3 614) aurait donné 30 %.
    ["parent isolé 1 enfant, 44 000 € (plafond propre au parent isolé)", 44000, "Divorcé(e)", 1, true, 2, "11%"],
    // Veuf : UNE part de base au plafonnement (CGI art. 197 I 2), plus la
    // réduction complémentaire de 2 011 € de sa part supplémentaire
    // (relecture V2-01). Plafond à 2,5 parts : 3 x 1 807 + 2 011 = 7 432.
    // 50 000 € : avantage 5 794 < 7 432 -> 11 % (quotient 20 000).
    ["veuf 1 enfant, 50 000 €", 50000, "Veuf(ve)", 1, false, 2.5, "11%"],
    // 150 000 € : avantage 17 541 > 7 432 -> 41 % (2 parts de base : 30 %).
    ["veuf 1 enfant, 150 000 €", 150000, "Veuf(ve)", 1, false, 2.5, "41%"],
    // 60 000 € : avantage 7 694 > 7 432 -> 30 % (quotient 60 000 à 1 part).
    ["veuf 1 enfant, 60 000 €", 60000, "Veuf(ve)", 1, false, 2.5, "30%"],
  ];
  it.each(cas)("%s -> %s", (_l, revenu, situation, nbEnfants, parentIsole, parts, attendu) => {
    const plafonnement = plafonnementDuQuotient({ situation, enfants: enfants(nbEnfants), parentIsole, parts }, REGLAGE);
    expect(tmiCalculee(revenu, parts, BAREME, plafonnement)).toBe(attendu);
  });
  it("invalide seul, 1,5 part, 40 000 € : 11 % (avantage 2 618 < 1 807 + 1 801), et non 30 %", () => {
    const plafonnement = plafonnementDuQuotient(
      { situation: "Célibataire", enfants: [], parentIsole: false, parts: 1.5, declarantsHandicapes: 1 }, REGLAGE,
    );
    expect(tmiCalculee(40000, 1.5, BAREME, plafonnement)).toBe("11%");
  });
  it("enfant invalide en résidence alternée : la moitié de la réduction complémentaire", () => {
    const plafonnement = plafonnementDuQuotient(
      { situation: "Marié(e)", enfants: [enfant({ handicap: true, gardeAlternee: true })], parentIsole: false, parts: 2.5 }, REGLAGE,
    );
    expect(plafonnement).toEqual({ partsDeBase: 2, plafond: 1807 + 1801 / 2 });
  });
  it("sans réglage, le quotient n'est pas plafonné (fiche lue avant le référentiel)", () => {
    expect(plafonnementDuQuotient({ situation: "Marié(e)", enfants: enfants(3), parentIsole: false, parts: 4 }, undefined)).toBeNull();
  });
});

/* -------------------------------------------- abattements, foyers inégaux */
describe("abattements de 10 % : couples inégaux, dirigeant art. 62, retraités", () => {
  const imposables = (lignes: LigneRevenu[]) => abattementsDuFoyer(lignes, P).map((c) => Math.round(c.base_imposable * 100) / 100);

  it("salaires très inégaux : 300 000 et 3 000 -> 285 445 et 2 491 (plafond et plancher par titulaire)", () => {
    expect(imposables([
      ligne({ montant_net: "300000" }),
      ligne({ titulaire: "personne2", montant_net: "3000" }),
    ])).toEqual([285445, 2491]);
  });
  it("gérant majoritaire : salaire 100 000 + art. 62 80 000 du même titulaire : un seul plafond (165 445 au total)", () => {
    const r = imposables([
      ligne({ montant_net: "100000" }),
      ligne({ categorie: "remuneration_gerance", montant_net: "80000" }),
    ]);
    expect(r[0] + r[1]).toBeCloseTo(165445, 2);
  });
  it("art. 62 seul, 200 000 -> 185 445", () => {
    expect(imposables([ligne({ categorie: "remuneration_gerance", montant_net: "200000" })])).toEqual([185445]);
  });
  it("un salaire de 1 € : plancher borné au revenu, imposable 0", () => {
    expect(imposables([ligne({ montant_net: "1" })])).toEqual([0]);
  });
  it("un salaire de 99 999 999 € : imposable 99 985 444", () => {
    expect(imposables([ligne({ montant_net: "99999999" })])).toEqual([99985444]);
  });
  it("frais réels supérieurs au salaire : imposable 0, jamais négatif", () => {
    expect(imposables([ligne({ montant_net: "40000", abattement: "frais_reels", frais_reels: "50000" })])).toEqual([0]);
  });
  it("deux petites pensions (2 000 et 1 000) : plancher de 454 chacun -> 1 546 et 546", () => {
    expect(imposables([
      ligne({ categorie: "pensions_retraites", montant_net: "2000" }),
      ligne({ categorie: "pensions_retraites", titulaire: "personne2", montant_net: "1000" }),
    ])).toEqual([1546, 546]);
  });
  it("une pension de 300 € : plancher borné à la pension, imposable 0", () => {
    expect(imposables([ligne({ categorie: "pensions_retraites", montant_net: "300" })])).toEqual([0]);
  });
  it("pensions 50 000 et 1 000 : plafond du foyer, 46 561 imposables au total", () => {
    const r = imposables([
      ligne({ categorie: "pensions_retraites", montant_net: "50000" }),
      ligne({ categorie: "pensions_retraites", titulaire: "personne2", montant_net: "1000" }),
    ]);
    expect(r[0] + r[1]).toBeCloseTo(46561, 1);
  });
  it("une pension de 99 999 999 € : imposable 99 995 560", () => {
    expect(imposables([ligne({ categorie: "pensions_retraites", montant_net: "99999999" })])).toEqual([99995560]);
  });
  it("pension brute 30 000 sans net : net estimé 27 270, imposable 24 543", () => {
    expect(imposables([ligne({ categorie: "pensions_retraites", montant_brut: "30000" })])).toEqual([24543]);
  });
  it("salaire et pension du même titulaire : deux forfaits distincts (14 555 + 4 439 plafonnés)", () => {
    const r = imposables([
      ligne({ montant_net: "200000" }),
      ligne({ categorie: "pensions_retraites", montant_net: "60000" }),
    ]);
    expect(r).toEqual([185445, 55561]);
  });
});

describe("micro, dividendes, BIC vente et service", () => {
  const imposable = (l: LigneRevenu) => Math.round(abattementsDuFoyer([l], P)[0].base_imposable * 100) / 100;
  const cas: [string, Partial<LigneRevenu>, number][] = [
    ["dividendes au barème 10 000 -> 6 000", { categorie: "rcm_dividendes", regime: "bareme", montant_brut: "10000" }, 6000],
    ["dividendes au PFU 10 000 -> 10 000", { categorie: "rcm_dividendes", regime: "pfu", montant_brut: "10000" }, 10000],
    ["LMNP micro-BIC 30 000 -> 15 000", { categorie: "bic", regime: "micro_bic", sous_type: "lmnp", montant_brut: "30000" }, 15000],
    ["LMP micro-BIC 60 000 -> 30 000", { categorie: "bic", regime: "micro_bic", sous_type: "lmp", montant_brut: "60000" }, 30000],
    ["BIC vente micro 100 000 -> 29 000", { categorie: "bic", regime: "micro_bic", sous_type: "vente", montant_brut: "100000" }, 29000],
    ["micro-BNC 400 : plancher 305 -> 95", { categorie: "bnc", regime: "micro_bnc", montant_brut: "400" }, 95],
    ["micro-BIC 200 : plancher borné aux recettes -> 0", { categorie: "bic", regime: "micro_bic", montant_brut: "200" }, 0],
    ["micro-BA 100 000 -> 13 000", { categorie: "ba", regime: "micro_ba", montant_brut: "100000" }, 13000],
    ["meublé de tourisme classé 40 000 -> 20 000", { categorie: "bic", regime: "micro_bic", sous_type: "tourisme_classe", montant_brut: "40000" }, 20000],
    ["BNC à la déclaration contrôlée, bénéfice net 125 000 -> 125 000", { categorie: "bnc", regime: "declaration_controlee", montant_brut: "180000", montant_net: "125000" }, 125000],
  ];
  it.each(cas)("%s", (_l, extra, attendu) => expect(imposable(ligne(extra))).toBe(attendu));
});

/* ------------------------------------------ revenus non imposables (back) */
/* `services/bilan_revenus.CATEGORIES_NON_IMPOSABLES` : allocations, bourses et
 * dons reçus ne portent pas un euro d'impôt (imposable 0 au serveur). L'écran
 * propose « Allocations » dans « Revenus » (BlocRevenus, CATEGORIES_SAISIE). */
describe("allocations, bourses, dons reçus : non imposables comme au serveur", () => {
  const cas: [string, string][] = [
    ["allocations (prestations sociales)", "prestations_sociales"],
    ["bourses", "bourses"],
    ["dons reçus", "dons_recus"],
  ];
  it.each(cas)("%s 6 000 : imposable 0", (_l, categorie) => {
    const s = synthese([ligne({ categorie, titulaire: "foyer", montant_net: "6000" })], P);
    expect(s.details[0].imposable).toBe(0);
  });
  /* « Revenus du foyer » est le total de la
     colonne de Revenus ; l'exonération joue sur le revenu imposable, pas ici. */
  it("salaire 30 000 + allocations 6 000 : revenus du foyer 36 000, le total de Revenus (serveur : 36 000)", () => {
    const s = synthese([
      ligne({ montant_net: "30000" }),
      ligne({ categorie: "prestations_sociales", titulaire: "foyer", montant_net: "6000" }),
    ], P);
    expect(revenusDuFoyerCalcules(s.details)).toBe(36000);
  });
  it("salaire 30 000 + allocations 6 000 : base du barème 27 000", () => {
    const s = synthese([
      ligne({ montant_net: "30000" }),
      ligne({ categorie: "prestations_sociales", titulaire: "foyer", montant_net: "6000" }),
    ], P);
    expect(separerPfu(s.details).baremeBase).toBe(27000);
  });
});

/* ------------------------------------------ bases de l'impôt, extrêmes */
describe("bases de l'impôt et nombres extrêmes", () => {
  it("dividendes PFU seuls : base du barème nulle, aucune TMI", () => {
    const s = synthese([ligne({ categorie: "rcm_dividendes", montant_brut: "50000" })], P);
    const b = basesDuFoyer({ details: s.details, rfrHistorique: 0 });
    expect([b.baremeBase, b.pfuBase, tmiCalculee(b.baremeBase, 1, BAREME)]).toEqual([0, 50000, null]);
  });
  it("TMI de 99 999 999 € à 6 parts : 45 %", () => expect(tmiCalculee(99999999, 6, BAREME)).toBe("45%"));
  it("TMI de 1 € : 0 %", () => expect(tmiCalculee(1, 1, BAREME)).toBe("0%"));
  it("tranches de 99 999 999 € à 1 part : la somme retombe sur le revenu", () => {
    const t = repartitionParTranche(99999999, 1, BAREME);
    expect(Math.round(t.reduce((s, x) => s + x.montant, 0))).toBe(99999999);
    expect(Math.round(t[4].montant)).toBe(99999999 - 181917);
  });
  it("tranches à 4,5 parts, 250 000 € : 52 200 / 80 905,50 / 247 491 -> bornées au revenu", () => {
    const t = repartitionParTranche(250000, 4.5, BAREME).map((x) => Math.round(x.montant * 100) / 100);
    // quotient 55 555,56 : 11 600 à 0 %, 17 979 à 11 %, 25 976,56 à 30 % ; x 4,5.
    expect(t).toEqual([52200, 80905.5, 116894.5, 0, 0]);
  });
  it("synthèse d'une fiche sans ligne : zéros, aucun NaN", () => {
    const s = synthese([], P);
    expect([s.foyer.brut, s.foyer.net, s.foyer.imposable, s.netRecurrent, s.netLocatif, s.brutLocatif]).toEqual([0, 0, 0, 0, 0, 0]);
  });
  it("une ligne entièrement vide : zéros, aucun NaN", () => {
    const s = synthese([ligne({ montant_net: "", montant_brut: "" })], P);
    expect([s.foyer.net, s.foyer.imposable].every((x) => x === 0)).toBe(true);
  });
  it("montant illisible « abc » : zéro, aucun NaN", () => {
    const s = synthese([ligne({ categorie: "pensions_retraites", montant_net: "abc" })], P);
    expect(Number.isNaN(s.foyer.imposable)).toBe(false);
    expect(s.foyer.imposable).toBe(0);
  });
});

/* ---------------------------------------------------------- plafonds PER */
describe("plafonds d'épargne retraite par année", () => {
  const AU = new Date("2026-11-17T12:00:00");
  it("cumul 2026 à 2023 avec un montant à espaces, 2022 ignorée : 11 637", () => {
    expect(cumulPlafonds({ "2026": "4637", "2025": "4 000", "2024": "", "2023": "3000", "2022": "9999" }, montantEnNombre, AU)).toBe(11637);
  });
  it("2023 vide : aucune année n'expire", () => {
    expect(anneeQuiExpire({ "2026": "4637", "2025": "4000" }, montantEnNombre, AU)).toBeNull();
  });
  it("2023 porte 3 000 : elle expire", () => {
    expect(anneeQuiExpire({ "2023": "3000" }, montantEnNombre, AU)).toBe("2023");
  });
  it("plafond de 8 PASS (37 680) sur les quatre années : 150 720", () => {
    expect(cumulPlafonds({ "2026": "37680", "2025": "37680", "2024": "37680", "2023": "37680" }, montantEnNombre, AU)).toBe(150720);
  });
  it("aucune saisie : cumul 0, aucune année qui expire", () => {
    expect([cumulPlafonds(undefined, montantEnNombre, AU), anneeQuiExpire(undefined, montantEnNombre, AU)]).toEqual([0, null]);
  });
  /* Même règle que l'encours négatif, question métier encore ouverte. */
  it.todo("question ouverte : un plafond PER négatif saisi est-il refusé ou compté 0 ({2026: 5 000, 2025: -2 000} : cumul 5 000) ?");
});
