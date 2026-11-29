import { describe, expect, it } from "vitest";

import { completudeBilan, type FaitsBilan } from "@/lib/completude-bilan";

const COMPLET: FaitsBilan = {
  personne: { civilite: "M.", nom: "Meunier", prenom: "Walter", dateNaissance: "1950-01-01", lieuNaissance: "Omaha", telephone: "0600000000", email: "a@b.fr", statutPro: "Salarié", profession: "Avocat" },
  adresse: { adresse: "1 rue X", codePostal: "75001", ville: "Paris" },
  situationMatrimoniale: "Célibataire",
  nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0, nbSocietes: 0,
  tmi: "30%", impotRevenu: "5000", capaciteEpargne: true, nbObjectifs: 1,
  blocsSansObjet: ["immobilier", "placementsInvestis", "epargneRetraite", "societes", "credit", "chargeRecurrente"],
};

describe("la complétude du bilan", () => {
  it("un client dont les blocs sans objet sont cochés « Aucun » atteint 100 %", () => {
    const r = completudeBilan(COMPLET);
    expect(r.global).toBe(100);
    expect(r.manquants).toEqual([]);
  });

  it("des blocs d'actifs vides, sans rien coché, valent « rien à déclarer »", () => {
    const r = completudeBilan({ ...COMPLET, blocsSansObjet: [] });
    expect(r.global).toBe(100);
    expect(r.parSection.patrimoine).toBe(100);
    expect(r.manquants).toEqual([]);
  });

  it("un bloc rempli compte sans « Aucun »", () => {
    const r = completudeBilan({ ...COMPLET, blocsSansObjet: [], nbBiens: 1, nbPlacementsInvestis: 1, nbEpargneRetraite: 1, nbSocietes: 1 });
    expect(r.global).toBe(100);
  });

  it("dit pourcentage par étiquette et champs vides", () => {
    const r = completudeBilan({ ...COMPLET, personne: { ...COMPLET.personne, email: "" }, tmi: "" });
    expect(r.parSection["etat-civil"]).toBeLessThan(100);
    expect(r.parSection.fiscalite).toBe(50);
    expect(r.manquants.map((m) => m.libelle)).toEqual(expect.arrayContaining(["Email", "TMI"]));
  });

  /* « Revenus du foyer » est calculé, il ne se saisit pas. Revenus
     n'exige rien (pas de case « Aucun ») ; un foyer sans revenu saisi reste à
     100 %. */
  it("Revenus n'exige rien, ni ligne ni réponse « Aucun revenu »", () => {
    expect(completudeBilan(COMPLET).manquants.map((m) => m.libelle)).not.toContain("Revenus du foyer");
    const sansRevenu = completudeBilan(COMPLET);
    expect(sansRevenu.manquants).toEqual([]);
    expect(sansRevenu.parSection.revenus).toBe(100);
    expect(sansRevenu.global).toBe(100);
  });
});

describe("liste validée par le cabinet : le couple et le régime matrimonial", () => {
  const PERSONNE2 = { civilite: "Mme", nom: "Meunier", prenom: "Nadine", dateNaissance: "1952-03-04" };

  it("sur un foyer à deux personnes, civilité, nom, prénom et date de naissance de la seconde comptent", () => {
    const r = completudeBilan({ ...COMPLET, situationMatrimoniale: "Marié(e)", regimeMatrimonial: "Communauté réduite aux acquêts", personne2: {} });
    expect(r.global).toBeLessThan(100);
    expect(r.manquants.map((m) => m.cle)).toEqual(["civilite2", "nom2", "prenom2", "dateNaissance2"]);
    expect(r.manquants.map((m) => m.section)).toEqual(["etat-civil", "etat-civil", "etat-civil", "etat-civil"]);
    const complet = completudeBilan({ ...COMPLET, situationMatrimoniale: "Marié(e)", regimeMatrimonial: "Communauté réduite aux acquêts", personne2: PERSONNE2 });
    expect(complet.global).toBe(100);
  });

  it("la seule date de naissance de la seconde personne manquante se nomme", () => {
    const r = completudeBilan({ ...COMPLET, situationMatrimoniale: "Pacsé(e)", regimeMatrimonial: "Séparation de biens", personne2: { ...PERSONNE2, dateNaissance: "" } });
    expect(r.manquants).toEqual([{ section: "etat-civil", cle: "dateNaissance2", libelle: "Date de naissance de la seconde personne" }]);
  });

  it("sans seconde personne saisie sur cette fiche, rien de plus n'est exigé", () => {
    expect(completudeBilan({ ...COMPLET, situationMatrimoniale: "Marié(e)", regimeMatrimonial: "Communauté réduite aux acquêts" }).global).toBe(100);
  });

  it("le régime matrimonial est exigé quand la situation est marié ou pacsé, pas autrement", () => {
    for (const situation of ["Marié(e)", "Pacsé(e)", "Remarié(e)"]) {
      const r = completudeBilan({ ...COMPLET, situationMatrimoniale: situation, regimeMatrimonial: "", personne2: PERSONNE2 });
      expect(r.manquants, situation).toEqual([{ section: "etat-civil", cle: "regimeMatrimonial", libelle: "Régime matrimonial" }]);
    }
    for (const situation of ["Célibataire", "Union libre", "Divorcé(e)", "Veuf(ve)", ""]) {
      expect(completudeBilan({ ...COMPLET, situationMatrimoniale: situation, regimeMatrimonial: "" }).manquants.map((m) => m.cle), situation)
        .not.toContain("regimeMatrimonial");
    }
  });
});

describe("ce que la complétude n'exige plus", () => {
  const SANS_AUCUN_REVENUS_CHARGES = ["immobilier", "placementsInvestis", "epargneRetraite", "societes"];

  it("sans compte courant, le patrimoine est complet", () => {
    const r = completudeBilan(COMPLET);
    expect(r.parSection.patrimoine).toBe(100);
    expect(r.manquants.map((m) => m.cle)).not.toContain("compteCourant");
  });

  it("une personne sans revenu saisi ni case « Aucun » reste complète", () => {
    const r = completudeBilan({ ...COMPLET, blocsSansObjet: SANS_AUCUN_REVENUS_CHARGES });
    expect(r.parSection.revenus).toBe(100);
    expect(r.manquants.map((m) => m.cle)).not.toContain("bloc.revenu");
  });

  it("une étiquette Charges vide, sans case « Aucun », compte comme complète", () => {
    const r = completudeBilan({ ...COMPLET, blocsSansObjet: SANS_AUCUN_REVENUS_CHARGES });
    expect(r.parSection.charges).toBe(100);
    expect(r.global).toBe(100);
    expect(r.manquants.map((m) => m.section)).not.toContain("charges");
  });
});

describe("Épargne retraite et Titres de sociétés ne sont plus exigés", () => {
  it("vides et sans case « Aucun », le patrimoine reste à 100 %", () => {
    const r = completudeBilan({ ...COMPLET, blocsSansObjet: ["immobilier", "placementsInvestis"] });
    expect(r.parSection.patrimoine).toBe(100);
    expect(r.manquants.map((m) => m.cle)).not.toContain("bloc.epargneRetraite");
    expect(r.manquants.map((m) => m.cle)).not.toContain("bloc.societes");
  });

  it("Immobilier et Supports financiers ne sont plus exigés non plus", () => {
    const r = completudeBilan({ ...COMPLET, blocsSansObjet: [] });
    expect(r.manquants.map((m) => m.cle)).not.toContain("bloc.immobilier");
    expect(r.manquants.map((m) => m.cle)).not.toContain("bloc.placementsInvestis");
  });
});

describe("Fiscalité avant Charges", () => {
  it("les rubriques de la complétude suivent l'ordre du menu", async () => {
    const { TITRES_SECTIONS } = await import("@/lib/completude-bilan");
    const ordre = Object.keys(TITRES_SECTIONS);
    expect(ordre.indexOf("fiscalite")).toBe(ordre.indexOf("revenus") + 1);
    expect(ordre.indexOf("charges")).toBe(ordre.indexOf("fiscalite") + 1);
  });
});
