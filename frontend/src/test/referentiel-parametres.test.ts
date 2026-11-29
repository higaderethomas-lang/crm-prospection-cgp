/**
 * Contrôle de la zone « paramètres », côté écran. Jumelle de
 * `backend/tests/test_parametres_fiscaux.py`.
 *
 * Les paramètres de l'écran viennent du serveur (`GET /referentiel/bilan`) :
 * la fixture reprend les valeurs servies par l'API locale. On
 * vérifie ici ce que l'écran en fait : seuils du régime par défaut, net
 * estimé, abattements micro, parts et TMI plafonnée, plafonnement des niches.
 *
 * Sources officielles (impôt 2026 sur les revenus 2025) : brochure IR 2026
 * (impots.gouv.fr, calcul de l'impôt), BOFiP BOI-BIC-DECLA-10-10-10 et
 * BOI-BNC-DECLA-10-10 (seuils micro 77 700 / 188 700 jusqu'en 2025),
 * BOI-BA-BASE-15-10 (micro-BA 120 000), service-public.gouv.fr F31179
 * (plafonnement global 10 000, majoré à 18 000 pour l'outre-mer et les Sofica).
 * Valeurs attendues calculées à la main ; un rouge est un constat.
 */
import { describe, expect, it } from "vitest";

import {
  abattement, netEstimeDepuisBrut, regimeParDefaut, type LigneRevenu, type ParametresBilan,
} from "@/lib/bilan-revenus";
import { plafondDesNiches, sousPlafonnement, tmiCalculee, totalNiches } from "@/lib/bilan-fiscalite";
import { montantEnNombre } from "@/lib/formats";
import { partsFiscales, plafonnementDuQuotient } from "@/lib/parts-fiscales";

const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 },
  { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 },
  { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];
const REGLAGE = { demi_part_euros: 1807, parent_isole_euros: 4262, veuf_euros: 2011, invalidite_euros: 1801 };

const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    pensions_retraites: { abattement_pct: 10, plancher_euros: 454, plafond_euros: 4439 },
    micro_bnc: { abattement_pct: 34, plancher_euros: 305 },
    micro_bic_vente: { abattement_pct: 71, plancher_euros: 305 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
    micro_bic_tourisme_classe: { abattement_pct: 50, plancher_euros: 305 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    // CGI art. 64 bis : plancher 305 (servi par l'API).
    micro_ba: { abattement_pct: 87, plancher_euros: 305 },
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
  id: `f3-${(n += 1)}`, titulaire: "personne1", categorie: "traitements_salaires", abattement: "auto", ...extra,
});

/* ------------------------------------------------ régime par défaut */
describe("régime par défaut : seuils des régimes micro (revenus 2025)", () => {
  const cas: [string, number, string | null][] = [
    // CGI art. 102 ter : micro-BNC jusqu'à 77 700 € (2023-2025), bornes incluses.
    ["bnc", 77700, "micro_bnc"],
    ["bnc", 77701, "reel"],
    // CGI art. 50-0 : BIC de services 77 700 €.
    ["bic", 77700, "micro_bic"],
    ["bic", 77701, "reel"],
    // CGI art. 69 : micro-BA, moyenne des recettes jusqu'à 120 000 €.
    ["ba", 120000, "micro_ba"],
    ["ba", 120001, "reel"],
    // CGI art. 32 : micro-foncier jusqu'à 15 000 €.
    ["fonciers", 15000, "micro_foncier"],
    ["fonciers", 15001, "reel"],
    // PFU par défaut.
    ["rcm_dividendes", 50000, "pfu"],
    ["rcm_interets", 50000, "pfu"],
    ["plus_values", 50000, "pfu"],
    // Sans régime : salaires, pensions.
    ["traitements_salaires", 50000, null],
    ["pensions_retraites", 50000, null],
  ];
  it.each(cas)("%s %d -> %s", (categorie, montant, attendu) => {
    expect(regimeParDefaut(categorie, montant)).toBe(attendu);
  });
});

/* ------------------------------------------------ net estimé du brut */
describe("net estimé depuis le brut (LFSS 2026)", () => {
  const cas: [string, number, number][] = [
    ["pensions_retraites", 10000, 9090],   // CSG 8,3 + CRDS 0,5 + CASA 0,3
    ["fonciers", 10000, 10000],            // net avant impôt, sans les 17,2 %
    ["plus_values", 10000, 8140],          // 18,6 %
    ["location_meubles", 10000, 8140],     // 18,6 % (BIC non professionnel)
    ["rcm_dividendes", 2500, 2035],        // 18,6 %
  ];
  it.each(cas)("%s %d -> %d", (categorie, brut, net) => {
    expect(netEstimeDepuisBrut(brut, categorie, P)).toBeCloseTo(net, 2);
  });
});

/* ------------------------------------------- abattements micro à l'écran */
describe("abattements micro à l'écran", () => {
  const imposable = (l: Partial<LigneRevenu>) => Math.round(abattement(ligne(l), P).base_imposable * 100) / 100;
  const cas: [string, Partial<LigneRevenu>, number][] = [
    ["micro-BNC 600 : plancher 305", { categorie: "bnc", regime: "micro_bnc", montant_brut: "600" }, 295],
    ["micro-BIC vente 400 : plancher 305", { categorie: "bic", regime: "micro_bic", sous_type: "vente", montant_brut: "400" }, 95],
    ["micro-BIC service 60 000", { categorie: "bic", regime: "micro_bic", montant_brut: "60000" }, 30000],
    ["micro-foncier 500 : pas de plancher", { categorie: "fonciers", regime: "micro_foncier", montant_brut: "500" }, 350],
    ["dividendes au barème 25 000", { categorie: "rcm_dividendes", regime: "bareme", montant_brut: "25000" }, 15000],
    // Droits d'auteur déclarés en BNC (CGI art. 92 et 102 ter) : micro-BNC, 34 %.
    ["droits d'auteur au micro-BNC 50 000", { categorie: "droits_auteur", regime: "micro_bnc", abattement: "micro", montant_brut: "50000" }, 33000],
    // Location de biens meubles : BIC de services, micro-BIC 50 %.
    ["location de biens meubles au micro-BIC 20 000", { categorie: "location_meubles", regime: "micro_bic", montant_brut: "20000" }, 10000],
  ];
  it.each(cas)("%s", (_l, l, attendu) => {
    expect(imposable(l)).toBe(attendu);
  });
});

/* ---------------------------------------- parts puis TMI, foyers neufs */
type Enfant = { aCharge: boolean; lien?: "enfant" | "autre"; gardeAlternee?: boolean; handicap?: boolean };
const e = (extra: Partial<Enfant> = {}): Enfant => ({ aCharge: true, lien: "enfant", ...extra });

describe("parts calculées puis TMI plafonnée (bornes de chaque plafond)", () => {
  const cas: [string, string, Enfant[], boolean, number, number, number, string][] = [
    // libellé, situation, enfants, parent isolé, déclarants invalides, revenu, parts attendues, TMI
    // Plafond 1 807 + 1 801 = 3 608 ; 86 000 : avantage 3 604,54 -> 30 %.
    ["invalide seul, 86 000", "Célibataire", [], false, 1, 86000, 1.5, "30%"],
    ["invalide seul, 87 000", "Célibataire", [], false, 1, 87000, 1.5, "41%"],
    // Plafond 903,5 ; 62 000 : avantage 858,98 -> 11 % ; 64 000 : 1 238,98 -> 30 %.
    ["mariés 1 alterné, 62 000", "Marié(e)", [e({ gardeAlternee: true })], false, 0, 62000, 2.25, "11%"],
    ["mariés 1 alterné, 64 000", "Marié(e)", [e({ gardeAlternee: true })], false, 0, 64000, 2.25, "30%"],
    // Plafond 7 228 ; 80 000 : 6 511,98 -> 11 % ; 84 000 : 7 271,98 -> 30 %.
    ["mariés 3 enfants, 80 000", "Marié(e)", [e(), e(), e()], false, 0, 80000, 4, "11%"],
    ["mariés 3 enfants, 84 000", "Marié(e)", [e(), e(), e()], false, 0, 84000, 4, "30%"],
    // Plafond 5 415 ; 78 000 : 4 855,98 -> 11 % ; 85 000 : 6 185,98 -> 30 %.
    ["mariés enfant invalide, 78 000", "Marié(e)", [e({ handicap: true })], false, 0, 78000, 3, "11%"],
    ["mariés enfant invalide, 85 000", "Marié(e)", [e({ handicap: true })], false, 0, 85000, 3, "30%"],
    // Veuf 1 enfant, plafond 7 432 ; 55 000 : 6 743,99 -> 11 %.
    ["veuf 1 enfant, 55 000", "Veuf(ve)", [e()], false, 0, 55000, 2.5, "11%"],
    // Parent isolé 1 alterné, plafond 2 131 ; 36 000 : 1 857,99 -> 11 %.
    ["parent isolé 1 alterné, 36 000", "Divorcé(e)", [e({ gardeAlternee: true })], true, 0, 36000, 1.5, "11%"],
    // Sans case T, plafond 1 807 : 30 %.
    ["célibataire 1 enfant sans parent isolé, 36 000", "Célibataire", [e()], false, 0, 36000, 1.5, "30%"],
  ];
  it.each(cas)("%s", (_l, situation, enfants, parentIsole, declarantsHandicapes, revenu, partsAttendues, tmi) => {
    const parts = partsFiscales({ situation, enfants, parentIsole, declarantsHandicapes });
    expect(parts).toBe(partsAttendues);
    const plafonnement = plafonnementDuQuotient({ situation, enfants, parentIsole, parts, declarantsHandicapes }, REGLAGE);
    expect(tmiCalculee(revenu, parts, BAREME, plafonnement)).toBe(tmi);
  });
  /* Brochure IR 2026 : « 1 079 € pour la demi-part excédant 1 part si vous êtes
     célibataire, divorcé/séparé ou veuf, que vous vivez seul, sans personne à
     charge et si vous remplissez les conditions de la case L ». Le code ne
     porte pas cette demi-part. */
  it.todo("question : la demi-part de la case L (personne seule ayant élevé un enfant), plafonnée à 1 079 €, entre-t-elle dans les parts ?");
});

/* ------------------------------------------- plafonnement global des niches */
describe("plafonnement global des niches (CGI art. 200-0 A)", () => {
  const l = (dispositif: string, montant: string) => ({ dispositif, montant, anneeFin: "" });
  it("Pinel 3 000 + FCPI 2 000 : 5 000 sous le plafond de 10 000", () => {
    expect(totalNiches(sousPlafonnement([l("Pinel", "3000"), l("FCPI / FIP", "2000")]), 0, montantEnNombre)).toBe(5000);
  });
  it("Dons 5 000 et Malraux 20 000 : hors plafonnement", () => {
    expect(totalNiches(sousPlafonnement([l("Dons", "5000"), l("Malraux", "20000")]), 0, montantEnNombre)).toBe(0);
  });
  /* Girardin industriel : la réduction n'est retenue que pour 44 % (34 % avec
     agrément) dans un plafond MAJORÉ à 18 000 € (service-public F31179,
     BOI-IR-LIQ-20-20-10). Une réduction Girardin de 15 000 € compte 6 600 €,
     sous 18 000 : la jauge de 10 000 € la montre dépassée à 150 %. */
  it("Girardin 15 000 : 6 600 retenus (44 %)", () => {
    expect(totalNiches(sousPlafonnement([l("Girardin", "15000")]), 0, montantEnNombre)).toBe(6600);
  });
  it("plafond de la jauge : 18 000 avec un Girardin en cours, 10 000 sans", () => {
    expect(plafondDesNiches([l("Girardin", "15000"), l("Pinel", "3000")])).toBe(18000);
    expect(plafondDesNiches([l("Pinel", "3000")])).toBe(10000);
    expect(plafondDesNiches([{ ...l("Girardin", "15000"), anneeFin: "2020" }], 2026)).toBe(10000);
  });
});
