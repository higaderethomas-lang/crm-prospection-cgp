import { describe, expect, it } from "vitest";

import { regimeParDefaut, synthese, type LigneRevenu } from "@/lib/bilan-revenus";
import * as impotRevenu from "@/lib/impot-revenu";
import { basesDuFoyer, repartitionParTranche, revenusDuFoyerCalcules, separerPfu } from "@/lib/impot-revenu";

const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 }, { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 }, { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];

/* Pas d'impôt recalculé : ni estimation ni complément PFU ; les bases, la TMI et
   les tranches restent. */
describe("plus d'impôt estimé", () => {
  it("la bibliothèque n'offre plus de calcul d'impôt", () => {
    expect(Object.keys(impotRevenu)).not.toContain("impotAvantReductions");
    expect(Object.keys(impotRevenu)).not.toContain("impotAvecPfu");
  });
});

describe("les revenus au PFU ne passent pas au barème", () => {
  const ligne = (regime: string | null, imposable: number) => ({ ligne: { regime }, imposable });

  it("sépare la base du PFU de celle du barème", () => {
    const { baremeBase, pfuBase } = separerPfu([ligne(null, 40000), ligne("pfu", 10000), ligne("bareme", 5000)]);
    expect(pfuBase).toBe(10000);
    expect(baremeBase).toBe(45000);
  });

  it("le PFU est le régime par défaut des dividendes, des intérêts ET des plus-values saisis", () => {
    expect(regimeParDefaut("rcm_dividendes", 5000)).toBe("pfu");
    expect(regimeParDefaut("rcm_interets", 5000)).toBe("pfu");
    expect(regimeParDefaut("plus_values", 20000)).toBe("pfu");
    // Les autres catégories gardent leur règle (micro sous le seuil, réel au-dessus, rien pour un salaire).
    expect(regimeParDefaut("fonciers", 12000)).toBe("micro_foncier");
    expect(regimeParDefaut("traitements_salaires", 60000)).toBeNull();
  });

  it("une ligne d'avant sans régime, dans une catégorie au PFU par défaut, va au PFU ; l'option barème reste respectée", () => {
    const { baremeBase, pfuBase } = separerPfu([
      { ligne: { regime: null, categorie: "rcm_interets" }, imposable: 1000 },
      { ligne: { regime: undefined, categorie: "plus_values" }, imposable: 2000 },
      { ligne: { regime: null, categorie: "rcm_dividendes" }, imposable: 4000 },
      { ligne: { regime: "bareme", categorie: "rcm_dividendes" }, imposable: 8000 },
      { ligne: { regime: null, categorie: "traitements_salaires" }, imposable: 16000 },
    ]);
    expect(pfuBase).toBe(7000);
    expect(baremeBase).toBe(24000);
  });
});

/* « Revenus du foyer » : la somme des revenus saisis avant abattements ; une
   saisie prime, et le barème applique toujours les abattements à partir de ce
   montant. */
const detail = (categorie: string, reference: number, abattu: number, regime: string | null = null) => ({
  ligne: { categorie, regime }, imposable: reference - abattu,
  abattement: { base_imposable: reference - abattu, montant: abattu },
});

describe("les revenus du foyer", () => {
  it("la somme des nets avant impôt et avant abattement, le total de Revenus", () => {
    expect(revenusDuFoyerCalcules([{ net: 50000 }, { net: 10000 }, { net: 3000 }])).toBe(63000);
  });

  /* Le capital d'un rachat n'est pas un revenu. */
  it("un rachat d'assurance-vie ne compte que sa part imposable saisie, rien sinon", () => {
    const P = { revenus: {}, micro: {} } as unknown as Parameters<typeof synthese>[1];
    const salaire: LigneRevenu = { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "50000" };
    const rachat: LigneRevenu = { id: "r", titulaire: "personne1", categorie: "rachats_assurance_vie", regime: "pfu", montant_net: "30000" };
    expect(revenusDuFoyerCalcules(synthese([salaire, rachat], P).details)).toBe(50000);
    expect(revenusDuFoyerCalcules(synthese([salaire, { ...rachat, montant_imposable: "4000" }], P).details)).toBe(54000);
  });

  it("les bases des lignes, PFU à part", () => {
    expect(basesDuFoyer({
      details: [detail("traitements_salaires", 50000, 5000), detail("rcm_dividendes", 4000, 0)],
      rfrHistorique: 0,
    })).toEqual({ baremeBase: 45000, pfuBase: 4000, avantDeductions: true });
  });

  it("une fiche d'avant, sans ligne : le revenu fiscal de référence stocké, déjà net des déductions", () => {
    expect(basesDuFoyer({
      details: [], rfrHistorique: 60000,
    })).toEqual({ baremeBase: 60000, pfuBase: 0, avantDeductions: false });
  });
});

describe("la part du revenu imposable dans chaque tranche, pour le foyer", () => {
  it("célibataire, 60 000 € : 11 600 à 0 %, 17 979 à 11 %, 30 421 à 30 %, rien au-delà", () => {
    expect(repartitionParTranche(60000, 1, BAREME)).toEqual([
      { tauxPct: 0, montant: 11600 }, { tauxPct: 11, montant: 17979 }, { tauxPct: 30, montant: 30421 },
      { tauxPct: 41, montant: 0 }, { tauxPct: 45, montant: 0 },
    ]);
  });

  it("couple, 2 parts : les bornes se lisent pour le foyer (bornes x parts)", () => {
    const r = repartitionParTranche(100000, 2, BAREME);
    expect(r.map((t) => t.montant)).toEqual([23200, 35958, 40842, 0, 0]);
    expect(r.reduce((s, t) => s + t.montant, 0)).toBe(100000);
  });

  it("rien d'imposable : toutes les tranches à zéro", () => {
    expect(repartitionParTranche(0, 1, BAREME).every((t) => t.montant === 0)).toBe(true);
  });
});
