import { describe, expect, it } from "vitest";

import {
  TYPES_PAR_BLOC, blocDuPlacement, chargesAnnuellesDuBien, controleParts, dureeDetention,
  libelleDuree, loyerAnnuelDuBien, patrimoineFinancier,
  plusValueLatente, repartitionPatrimoine, taxesFoncieresDuFoyer, typesProposes,
  decouvertsDuPatrimoine,
} from "@/lib/bilan-patrimoine";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { lignesDerivees, regimeParDefaut } from "@/lib/bilan-revenus";

const enNombre = (s: string) => Number(s.replace(/\s/g, "")) || 0;

describe("les blocs du patrimoine", () => {
  it("classe une ligne d'avant par son type, sans la réécrire", () => {
    expect(blocDuPlacement({ type: "Livret A" })).toBe("disponibilites");
    expect(blocDuPlacement({ type: "Compte de dépôt / courant" })).toBe("disponibilites");
    expect(blocDuPlacement({ type: "PER" })).toBe("retraite");
    expect(blocDuPlacement({ type: "Crypto-actifs" })).toBe("alternatifs");
    expect(blocDuPlacement({ type: "Assurance-vie" })).toBe("investie");
    expect(blocDuPlacement({ type: "Private Equity" })).toBe("investie");
  });

  it("une ligne neuve sans type reste dans le bloc où on l'a ajoutée", () => {
    expect(blocDuPlacement({ type: "", bloc: "retraite" })).toBe("retraite");
  });

  it("les crypto-actifs ne se rangent qu'en alternatifs", () => {
    expect(TYPES_PAR_BLOC.alternatifs).toContain("Crypto-actifs");
    expect(TYPES_PAR_BLOC.investie).not.toContain("Crypto-actifs");
  });

  it("garde dans le menu un type retiré, sur la ligne qui le porte", () => {
    expect(typesProposes("investie", "Private Equity")).toContain("Private Equity");
  });

  it("range comptes courants et livrets dans les mêmes disponibilités, comme le total du bloc", () => {
    const parts = repartitionPatrimoine([
      { type: "Compte courant", encours: "1000" },
      { type: "Livret A", encours: "2000" },
      { type: "Assurance-vie", encours: "3000" },
      { type: "PER individuel", encours: "4000" },
      { type: "Crypto-actifs", encours: "500" },
    ], 100, 300000, 0, enNombre);
    expect(parts.map((p) => [p.code, p.valeur])).toEqual([
      ["comptes", 3100], ["investie", 3000],
      ["retraite", 4000], ["immobilier", 300000], ["alternatifs", 500],
    ]);
  });
});

describe("les loyers et charges d'un bien", () => {
  it("lit l'année, et le mois sur une fiche d'avant", () => {
    expect(loyerAnnuelDuBien({ loyerAnnuel: "9000", loyerMensuel: "1" }, enNombre)).toBe(9000);
    expect(loyerAnnuelDuBien({ loyerMensuel: "800" }, enNombre)).toBe(9600);
  });

  it("au réel seulement, les charges déductibles ; ailleurs, aucune charge de bien", () => {
    expect(chargesAnnuellesDuBien({ regimeFiscalLoyers: "reel", chargesDeductibles: "2 400", fraisGestion: "500" }, enNombre)).toBe(2400);
    expect(chargesAnnuellesDuBien({ regimeFiscalLoyers: "micro", chargesDeductibles: "2 400", fraisGestion: "500" }, enNombre)).toBe(0);
    expect(chargesAnnuellesDuBien({ taxeFonciere: "1000", fraisGestion: "500" }, enNombre)).toBe(0);
  });

  it("au réel sans saisie, reprend copropriété, gestion et assurance d'avant, jamais la taxe foncière", () => {
    const bien = { regimeFiscalLoyers: "reel", taxeFonciere: "1 200", chargesCopropriete: "900", fraisGestion: "700", autresChargesBien: "100" };
    expect(chargesAnnuellesDuBien(bien, enNombre)).toBe(1700);
    // Une saisie, même à zéro, fait foi.
    expect(chargesAnnuellesDuBien({ ...bien, chargesDeductibles: "0" }, enNombre)).toBe(0);
    // La résidence principale n'a aucune charge de bien, même restée « au réel ».
    expect(chargesAnnuellesDuBien({ ...bien, type: "Résidence principale", chargesDeductibles: "900" }, enNombre)).toBe(0);
  });

  it("la ligne « Taxes foncières » du foyer fait foi ; vide, elle reprend les biens", () => {
    const biens = [{ taxeFonciere: "1 500" }, { taxeFonciere: "900" }];
    expect(taxesFoncieresDuFoyer({ biensImmobiliers: biens }, enNombre)).toBe(2400);
    expect(taxesFoncieresDuFoyer({ taxeFonciere: "2 000", biensImmobiliers: biens }, enNombre)).toBe(2000);
    expect(taxesFoncieresDuFoyer({ taxeFoncierePersonne1: "300", biensImmobiliers: biens }, enNombre)).toBe(300);
    expect(taxesFoncieresDuFoyer({}, enNombre)).toBe(0);
  });

  it("remonte dans la bonne catégorie", () => {
    const [foncier, meuble] = lignesDerivees([
      { description: "T2", loyerAnnuel: "9000", regimeLocatif: "fonciers", attribution: "Commun" },
      { description: "Studio", loyerAnnuel: "6000", regimeLocatif: "bic", attribution: "Commun" },
    ]);
    expect(foncier).toMatchObject({ categorie: "fonciers", montant_brut: "9000" });
    // Sans régime choisi, le micro-BIC de droit sous 77 700 €.
    expect(meuble).toMatchObject({ categorie: "bic", regime: "micro_bic" });
  });
});

describe("le régime par défaut d'un revenu", () => {
  it("micro sous le seuil, réel au-dessus", () => {
    expect(regimeParDefaut("bnc", 60000)).toBe("micro_bnc");
    expect(regimeParDefaut("bnc", 90000)).toBe("reel");
    expect(regimeParDefaut("fonciers", 12000)).toBe("micro_foncier");
    expect(regimeParDefaut("traitements_salaires", 60000)).toBeNull();
  });
});

describe("la durée de détention et la plus-value d'un bien", () => {
  const JOUR = new Date(2026, 10, 6);

  it("compte les années et les mois pleins depuis l'acquisition", () => {
    expect(dureeDetention("05/08/2018", JOUR)).toEqual({ annees: 8, mois: 3 });
    expect(dureeDetention("2018-11-06", JOUR)).toEqual({ annees: 8, mois: 0 });
  });

  it("le mois n'est pas plein tant que le jour d'acquisition n'est pas passé", () => {
    expect(dureeDetention("07/08/2018", JOUR)).toEqual({ annees: 8, mois: 2 });
  });

  it("une date illisible ou future n'a pas de durée", () => {
    expect(dureeDetention("bientôt", JOUR)).toBeNull();
    expect(dureeDetention("", JOUR)).toBeNull();
    expect(dureeDetention("01/01/2030", JOUR)).toBeNull();
  });

  it("se lit en toutes lettres", () => {
    expect(libelleDuree({ annees: 8, mois: 3 })).toBe("8 ans et 3 mois");
    expect(libelleDuree({ annees: 1, mois: 0 })).toBe("1 an");
    expect(libelleDuree({ annees: 0, mois: 11 })).toBe("11 mois");
    expect(libelleDuree({ annees: 2, mois: 1 })).toBe("2 ans et 1 mois");
  });

  it("la plus-value latente est la valeur moins le prix d'achat, avec son pourcentage", () => {
    expect(plusValueLatente("200 000", "320 000", enNombre)).toEqual({ montant: 120000, pct: 60 });
    expect(plusValueLatente("400 000", "300 000", enNombre)).toEqual({ montant: -100000, pct: -25 });
  });

  it("sans prix d'achat ou sans valeur, pas de plus-value inventée", () => {
    expect(plusValueLatente("", "320 000", enNombre)).toBeNull();
    expect(plusValueLatente("200 000", "", enNombre)).toBeNull();
  });
});

describe("le contrôle des parts de détention", () => {
  it("rien à dire quand les parts font 100 %", () => {
    expect(controleParts("indivision", [
      { nom: "A", part: "60" }, { nom: "B", part: "40" },
    ], enNombre)).toBeNull();
  });

  it("dit l'écart quand le total n'est pas 100 %", () => {
    expect(controleParts("indivision", [
      { nom: "A", part: "60" }, { nom: "B", part: "30" },
    ], enNombre)).toMatch(/90 %/);
    expect(controleParts("indivision", [
      { nom: "A", part: "70" }, { nom: "B", part: "50" },
    ], enNombre)).toMatch(/120 %/);
  });

  it("ne dit rien tant qu'aucun détenteur n'est saisi", () => {
    expect(controleParts("pleine_propriete", [], enNombre)).toBeNull();
  });

  it("en démembrement, chaque droit fait 100 % de son côté", () => {
    expect(controleParts("nue_propriete", [
      { nom: "Enfant", part: "100", droit: "nue_propriete" },
      { nom: "Parent", part: "100", droit: "usufruit" },
    ], enNombre)).toBeNull();
    expect(controleParts("nue_propriete", [
      { nom: "Enfant 1", part: "30", droit: "nue_propriete" },
      { nom: "Enfant 2", part: "30", droit: "nue_propriete" },
      { nom: "Parent", part: "100", droit: "usufruit" },
    ], enNombre)).toMatch(/nue-propriété.*60 %/);
  });

  it("en démembrement, un détenteur sans droit est signalé", () => {
    expect(controleParts("usufruit", [
      { nom: "Parent", part: "100" },
    ], enNombre)).toMatch(/droit/);
  });
});

describe("le patrimoine financier, une seule définition", () => {
  const placements = [
    { type: "Compte courant", encours: "12 000" },
    { type: "Livret A", encours: "2 000", bloc: "disponibilites" as const },
    { type: "Assurance-vie", encours: "70 000" },
    { type: "PER", encours: "30 000" },
    { type: "Crypto-actifs", encours: "9 000" },
  ];

  /* Placements alternatifs compris. Jumelle de
     `test_le_patrimoine_financier_est_la_jumelle_de_l_ecran` (serveur). */
  it("disponibilités + supports financiers + épargne retraite + placements alternatifs", () => {
    expect(patrimoineFinancier(placements, 0, enNombre)).toBe(123000);
  });

  it("les cases de liquidités d'avant comptent ; une part pondère chaque ligne", () => {
    expect(patrimoineFinancier(placements, 5000, enNombre)).toBe(128000);
    expect(patrimoineFinancier(placements, 0, enNombre, () => 0.5)).toBe(61500);
  });

  it("un foyer de référence : 586 000 € plus 15 000 € de Bitcoin font 601 000 €", () => {
    const fiche = [
      { type: "Livret A", encours: "86 000", bloc: "disponibilites" as const },
      { type: "Assurance-vie", encours: "500 000", bloc: "investie" as const },
    ];
    expect(patrimoineFinancier(fiche, 0, enNombre)).toBe(586000);
    expect(patrimoineFinancier([...fiche, { type: "Crypto-actifs", encours: "15 000", bloc: "alternatifs" as const }], 0, enNombre)).toBe(601000);
  });

  it("se recoupe avec la synthèse du patrimoine : disponibilités + supports + retraite + alternatifs", () => {
    const parts = repartitionPatrimoine(placements, 0, 0, 0, enNombre);
    const somme = parts.filter((p) => ["comptes", "investie", "retraite", "alternatifs"].includes(p.code)).reduce((t, p) => t + p.valeur, 0);
    expect(somme).toBe(patrimoineFinancier(placements, 0, enNombre));
  });

  /* Pas de bandeau (ni de répartition par personne). */
  /* Les Objectifs ne calculent plus de montant à réorienter. */
  it("la fiche n'a qu'une source : le net et les supports R1 lisent `totalFinancier`, calculé par `patrimoineFinancier`", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
    expect(fiche).toMatch(/const totalFinancier = patrimoineFinancier\(/);
    // Les placements alternatifs sont dans `totalFinancier`, comptés une fois.
    expect(fiche).toMatch(/patrimoineNet = totalImmo \+ totalFinancier \+ totalSocietes - passifFoyer/);
    expect(fiche).not.toMatch(/totalAlternatifs/);
    // Aucune autre somme de tous les encours ne se dit « financier ».
    expect(fiche).not.toMatch(/financier: data\.placementsFinanciers\.reduce/);
  });
});

/* Un découvert sort de l'anneau ; resté dans la valeur nette, « X €
   d'actifs · Y € de crédits » ne se réconcilierait plus. Il compte dans les
   crédits affichés. */
describe("un découvert compte dans les crédits de la synthèse", () => {
  const placements = [
    { type: "Compte courant", encours: "-5000" }, { type: "Livret A", encours: "2000" },
    { type: "Assurance-vie", encours: "10000" },
  ];
  it("disponibilités à -3 000 € : hors de l'anneau, 3 000 € de découvert", () => {
    expect(repartitionPatrimoine(placements, 0, 200000, 0, enNombre).map((p) => p.code)).toEqual(["investie", "immobilier"]);
    expect(decouvertsDuPatrimoine(placements, 0, 200000, 0, enNombre)).toBe(3000);
    // 210 000 € d'actifs moins 3 000 € de découvert : la valeur nette de 207 000 € se réconcilie.
  });
  it("disponibilités positives : aucun découvert", () => {
    expect(decouvertsDuPatrimoine([{ type: "Compte courant", encours: "1000" }], 0, 0, 0, enNombre)).toBe(0);
  });
});
