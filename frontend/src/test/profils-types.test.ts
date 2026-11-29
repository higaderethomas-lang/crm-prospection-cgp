/**
 * Quatre profils types, les calculs vérifiés de bout en bout sur les fonctions
 * pures : parts, TMI (l'impôt estimé est retiré), capacité d'emprunt, crédit
 * dynamique, rentabilité locative, complétude. La répartition par personne
 * (tuile du bandeau) est retirée avec lui.
 */
import { describe, expect, it } from "vitest";

import { tmiCalculee } from "@/lib/bilan-fiscalite";
import { capitalEmpruntable } from "@/lib/credit-inverse";
import { partsFiscales } from "@/lib/parts-fiscales";
import { rentabiliteSemiNette, revenuImposableDuBien } from "@/lib/bilan-patrimoine";
import { completudeBilan, type FaitsBilan } from "@/lib/completude-bilan";

const n = (s: string) => Number(s) || 0;
const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 }, { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 }, { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];
/* Plus d'impôt estimé ; la TMI reste calculée. */
const tmi = (revenu: number, parts: number) => tmiCalculee(revenu, parts, BAREME);

describe("profil 1 : célibataire salarié", () => {
  it("une part, TMI cohérente", () => {
    const parts = partsFiscales({ situation: "Célibataire", enfants: [], parentIsole: false });
    expect(parts).toBe(1);
    expect(tmi(36000 * 0.9, parts)).toBe("30%"); // abattement de 10 %
  });
});

describe("profil 2 : couple avec deux enfants et un bien locatif", () => {
  const enfants = [{ aCharge: true }, { aCharge: true, gardeAlternee: true }];
  it("2,75 parts : couple, un enfant, un enfant en garde alternée", () => {
    expect(partsFiscales({ situation: "Marié(e)", enfants, parentIsole: false })).toBe(2.75);
  });
  it("rentabilité nette et revenu imposable du bien locatif", () => {
    const bien = { prixAchat: "200000", loyerAnnuel: "10000", taxeFonciere: "1000", chargesCopropriete: "1000", regimeFiscalLoyers: "micro" };
    // Au micro aussi, la nette lit les charges du bien ; taxe foncière retirée.
    expect(rentabiliteSemiNette(bien, n)).toBeCloseTo(4, 5);
    expect(revenuImposableDuBien(bien, n, { foncier: 30, bic: 50 })).toBe(7000);
  });
  it("le couple reste à 100 % quand tout est renseigné, et perd la date de naissance du conjoint", () => {
    const faits: FaitsBilan = {
      personne: { civilite: "M.", nom: "Lefort", prenom: "Paul", dateNaissance: "1944-01-19", lieuNaissance: "Newton", telephone: "0600000000", email: "p@l.fr", statutPro: "Salarié", profession: "Gérant de fonds" },
      personne2: { civilite: "Mme", nom: "Lefort", prenom: "Abby", dateNaissance: "1946-05-02" },
      adresse: { adresse: "1 rue X", codePostal: "75001", ville: "Paris" },
      situationMatrimoniale: "Marié(e)", regimeMatrimonial: "Communauté réduite aux acquêts",
      nbBiens: 1, nbPlacementsInvestis: 1, nbEpargneRetraite: 0, nbSocietes: 0,
      tmi: "30%", impotRevenu: "9000",
      capaciteEpargne: true, nbObjectifs: 2,
      blocsSansObjet: ["epargneRetraite", "societes"],
    };
    expect(completudeBilan(faits).global).toBe(100);
    const sansDate = completudeBilan({ ...faits, personne2: { ...faits.personne2, dateNaissance: "" } });
    expect(sansDate.global).toBeLessThan(100);
    expect(sansDate.manquants.map((m) => m.cle)).toEqual(["dateNaissance2"]);
    expect(completudeBilan({ ...faits, regimeMatrimonial: "" }).manquants.map((m) => m.cle)).toEqual(["regimeMatrimonial"]);
  });
});

describe("profil 3 : dirigeant avec holding", () => {
  it("capacité d'emprunt : la mensualité disponible projetée à 20 et 25 ans", () => {
    const m = 2000;
    expect(capitalEmpruntable(m, 3.5, 25)).toBeGreaterThan(capitalEmpruntable(m, 3.5, 20));
    expect(capitalEmpruntable(m, 3.5, 20)).toBeCloseTo(344800, -3);
  });
  it("célibataire à haut revenu : TMI 41 %", () => {
    expect(tmi(120000, 1)).toBe("41%");
  });
});

describe("profil 4 : retraité", () => {
  it("couple retraité sans enfant : deux parts, TMI à 11 %", () => {
    const parts = partsFiscales({ situation: "Marié(e)", enfants: [], parentIsole: false });
    expect(parts).toBe(2);
    expect(tmi(40000, parts)).toBe("11%");
  });
  it("un retraité sans actif ni passif autre que son compte courant atteint 100 %", () => {
    const faits: FaitsBilan = {
      personne: { civilite: "M.", nom: "Texier", prenom: "Jacky", dateNaissance: "1950-01-01", lieuNaissance: "Winchester", telephone: "0600000000", email: "j@t.fr", statutPro: "Retraité(e)", profession: "Gérant" },
      adresse: { adresse: "1 rue X", codePostal: "75001", ville: "Paris" }, situationMatrimoniale: "Veuf(ve)",
      nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0, nbSocietes: 0,
      tmi: "11%", impotRevenu: "1500",
      capaciteEpargne: true, nbObjectifs: 1,
      blocsSansObjet: ["immobilier", "placementsInvestis", "epargneRetraite", "societes", "credit", "chargeRecurrente"],
    };
    expect(completudeBilan(faits).global).toBe(100);
  });
});
