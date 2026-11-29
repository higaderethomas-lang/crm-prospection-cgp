/**
 * Corrections des calculs du bilan. Mêmes cas, mêmes chiffres que
 * `backend/tests/test_corrections_calculs.py`.
 *
 * - l'info-bulle des charges annuelles dit la règle retenue (loyer brut,
 *   frais réels hors budget, déjà dans Emprunts et Taxes foncières) ;
 * - des frais réels négatifs saisis sur une ligne ne grossissent pas
 *   l'imposable (corpus partagé `cas_reference_bilan.json`) ;
 * - un montant d'actif négatif ne compte pas dans les totaux (la ligne
 *   dit « - »), sauf un découvert en disponibilités ;
 * - une ligne d'avant qui remplace le loyer d'un bien suit le régime de
 *   ce bien (au réel : pas d'abattement de 30 %).
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { encoursDuPlacement, patrimoineFinancier, valeurDActif } from "@/lib/bilan-patrimoine";
import {
  abattement, FONCIERS, lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan,
} from "@/lib/bilan-revenus";
import { montantEnNombre } from "@/lib/formats";
import { contributionsDuPatrimoineNet } from "@/lib/patrimoine-par-detenteur";

const source = (chemin: string) => readFileSync(resolve(__dirname, "..", chemin), "utf-8");

const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    pensions_retraites: { abattement_pct: 10, plancher_euros: 454, plafond_euros: 4439 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
  },
} as unknown as ParametresBilan;

describe("l'info-bulle des charges annuelles du foyer dit la règle", () => {
  const fiche = source("pages/FicheClient.tsx");
  it("plus de « déjà déduites de leurs loyers »", () => {
    expect(fiche).not.toContain("déjà déduites de leurs loyers");
  });
  it("les frais réels hors budget, déjà dans Emprunts et Taxes foncières ; le reste en « Autre charge »", () => {
    const note = /<Note texte="(Total annuel : charges récurrentes[^"]*)"/.exec(fiche)?.[1] ?? "";
    expect(note).toContain("Les frais réels des biens loués ne sont pas comptés ici");
    expect(note).toContain("Emprunts");
    expect(note).toContain("Taxes foncières");
    expect(note).toContain("Autre charge");
  });
});

describe("des frais réels négatifs saisis sur une ligne", () => {
  it("foncier 10 000 €, frais « -5000 » : abattement 0, imposable 10 000 (pas 15 000)", () => {
    const calcul = abattement({
      id: "f", titulaire: "personne1", categorie: FONCIERS, montant_net: "10000",
      abattement: "frais_reels", frais_reels: "-5000",
    } as LigneRevenu, P);
    expect(calcul.montant).toBe(0);
    expect(calcul.base_imposable).toBe(10000);
  });
  it("salaire 60 000 €, frais « -9 500 » : abattement 0, imposable 60 000", () => {
    const calcul = abattement({
      id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "60000",
      abattement: "frais_reels", frais_reels: "-9 500",
    } as LigneRevenu, P);
    expect([calcul.montant, calcul.base_imposable]).toEqual([0, 60000]);
  });
});

describe("un montant d'actif négatif ne compte pas", () => {
  it("valeurDActif : négatif, vide ou texte valent 0 ; un positif se lit tel quel", () => {
    expect(["-5000", "", "abc", "345 000", "0", "999 999 999"].map((m) => valeurDActif(m, montantEnNombre)))
      .toEqual([0, 0, 0, 345000, 0, 999999999]);
    expect(valeurDActif(undefined, montantEnNombre)).toBe(0);
  });
  it("patrimoine financier : 225 000 + 150 000 + (-5 000) + liquidités 1 000 = 376 000", () => {
    const placements = [
      { bloc: "investie" as const, encours: "225 000" },
      { bloc: "disponibilites" as const, encours: "150 000" },
      { bloc: "retraite" as const, encours: "-5000" },
    ];
    expect(patrimoineFinancier(placements, 1000, montantEnNombre)).toBe(376000);
  });
  it("tient : en disponibilités, un découvert se déduit (-2 000 + 50 000 = 48 000)", () => {
    const placements = [
      { type: "Compte courant", encours: "-2000" },
      { type: "Assurance-vie", encours: "50000" },
    ];
    expect(patrimoineFinancier(placements, 0, montantEnNombre)).toBe(48000);
    expect(encoursDuPlacement({ type: "Compte courant", encours: "-2000" }, montantEnNombre)).toBe(-2000);
    expect(encoursDuPlacement({ type: "Assurance-vie", encours: "-2000" }, montantEnNombre)).toBe(0);
    expect(encoursDuPlacement({ bloc: "alternatifs", type: "Or", encours: "-1" }, montantEnNombre)).toBe(0);
  });
  it("barres par détenteur : la même lecture que les totaux (225 000 - 2 000 de découvert, rien des négatifs)", () => {
    const contributions = contributionsDuPatrimoineNet({
      biens: [{ valeur: "-20000", attribution: "personne1" }],
      placements: [
        { encours: "225000", attribution: "personne1", bloc: "investie" },
        { encours: "-5000", attribution: "personne1", bloc: "investie" },
        { encours: "-2000", attribution: "personne2", type: "Compte courant" },
      ],
      liquidites: [], societes: [], titres: [{ valeur: "-1000", attribution: "personne2" }], credits: [],
    }, { personnes: ["personne1", "personne2"], cibleDe: (a) => a ?? null, cleDePosition: (p) => p }, montantEnNombre);
    expect(contributions.reduce((s, c) => s + c.montant, 0)).toBe(223000);
    expect(contributions.filter((c) => c.montant < 0)).toEqual([{ cle: "personne2", montant: -2000 }]);
  });

  it("la fiche lit l'immobilier et les titres attribués par la même règle", () => {
    const fiche = source("pages/FicheClient.tsx");
    // Sur la fiche sans l'ajout en cours (`enregistre`), même règle.
    expect(fiche).toMatch(/const totalImmo = enregistre\.biensImmobiliers\.reduce\(\(s, b\) => s \+ valeurDActif\(b\.valeur, parseNum\), 0\)/);
    expect(fiche).toMatch(/const totalTitresAttribues = enregistre\.titresAttribues\.reduce\(\(s, t\) => s \+ valeurDActif\(t\.valeur, parseNum\), 0\)/);
  });
});

describe("une ligne d'avant qui remplace le loyer d'un bien suit son régime", () => {
  const AU_REEL = { type: "Investissement locatif", description: "T2", attribution: "personne1", loyerAnnuel: "10000",
    regimeFiscalLoyers: "reel" as "" | "micro" | "reel", chargesDeductibles: "5000" };
  const ANCIENNE: LigneRevenu = {
    id: "a", titulaire: "personne1", categorie: FONCIERS, libelle: "Loyers - T2", montant_net: "5000",
    remplace: "bien:0:loyer",
  } as LigneRevenu;

  it("bien au réel : la ligne d'avant (net 5 000, déjà net de charges) est au réel, imposable 5 000 (pas 3 500)", () => {
    const lignes = lignesDuBilan([ANCIENNE], [AU_REEL]);
    expect(lignes).toHaveLength(1);
    expect(lignes[0].regime).toBe("reel");
    const s = synthese(lignes, P);
    expect(s.details[0].imposable).toBe(5000);
    expect(s.details[0].abattement.methode).toBe("aucun");
  });

  it("bien au micro : la ligne d'avant reste au micro (5 000 x 70 % = 3 500)", () => {
    const lignes = lignesDuBilan([ANCIENNE], [{ ...AU_REEL, regimeFiscalLoyers: "micro" as const }]);
    expect(lignes[0].regime).toBe("micro_foncier");
    expect(synthese(lignes, P).details[0].imposable).toBe(3500);
  });

  it("bien sans régime choisi, foyer sous 15 000 : micro de droit, comme le bien", () => {
    const lignes = lignesDuBilan([ANCIENNE], [{ ...AU_REEL, regimeFiscalLoyers: "" as const }]);
    expect(lignes[0].regime).toBe("micro_foncier");
  });

  it("le bien à 60 / 40 : la ligne d'avant d'un détenteur suit le réel du bien", () => {
    const partage = { ...AU_REEL, repartition: [{ titulaire: "personne1", part: 60 }, { titulaire: "personne2", part: 40 }] };
    const lignes = lignesDuBilan([{ ...ANCIENNE, remplace: "bien:0:loyer:personne1" }], [partage]);
    expect(lignes.find((l) => l.id === "a")!.regime).toBe("reel");
    // L'autre détenteur garde sa ligne remontée du bien.
    expect(lignes.map((l) => l.source ?? l.id)).toEqual(["a", "bien:0:loyer:personne2"]);
  });

  it("bien disparu : la ligne d'avant garde la règle du foyer", () => {
    const lignes = lignesDuBilan([{ ...ANCIENNE, remplace: "bien:3:loyer" }], [AU_REEL]);
    expect(lignes[0].regime).toBe("micro_foncier");
  });
});
