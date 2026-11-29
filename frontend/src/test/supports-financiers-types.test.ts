import { describe, expect, it } from "vitest";
import { TYPES_PAR_BLOC, blocDuPlacement, repartitionPatrimoine, typesProposes } from "@/lib/bilan-patrimoine";
import { completudeBilan, BLOCS_SANS_OBJET } from "@/lib/completude-bilan";

describe("le CAT dans les disponibilités", () => {
  it("« CAT (compte à terme) » est proposé et classé en disponibilités", () => {
    expect(TYPES_PAR_BLOC.disponibilites).toContain("CAT (compte à terme)");
    expect(blocDuPlacement({ type: "CAT (compte à terme)" })).toBe("disponibilites");
  });
});

describe("Supports financiers", () => {
  it("la liste des types est celle du cabinet, avec la saisie libre en dernier", () => {
    expect(TYPES_PAR_BLOC.investie).toEqual([
      "Assurance-vie", "Compte-titres ordinaire (CTO)", "PEA", "PEA-PME", "Contrat de capitalisation",
      "PEE (plan d'épargne entreprise)", "Actions", "Obligations", "Autre",
    ]);
  });

  it("un type d'avant (« Compte-titres ») reste dans le menu de sa ligne et dans le même bloc", () => {
    expect(typesProposes("investie", "Compte-titres")).toContain("Compte-titres");
    expect(blocDuPlacement({ type: "Compte-titres" })).toBe("investie");
    expect(blocDuPlacement({ type: "Actions" })).toBe("investie");
  });

  it("la répartition du patrimoine parle de supports financiers", () => {
    const parts = repartitionPatrimoine([{ type: "PEA", encours: "100" }], 0, 0, 0, Number);
    expect(parts.map((p) => p.nom)).toEqual(["Supports financiers"]);
  });
});

describe("placements alternatifs sans case « Aucun »", () => {
  it("ne figure plus parmi les blocs qui se valident par « Aucun »", () => {
    expect(Object.keys(BLOCS_SANS_OBJET)).not.toContain("placementsAlternatifs");
  });

  it("ne retient pas la complétude quand il est vide", () => {
    const faits = {
      personne: { civilite: "M", nom: "A", prenom: "B", dateNaissance: "01/01/1980", lieuNaissance: "Paris", telephone: "0102030405", email: "a@b.fr", statutPro: "Salarié(e)", profession: "X" },
      adresse: { adresse: "1 rue", codePostal: "75001", ville: "Paris" },
      situationMatrimoniale: "Célibataire",
      nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0, nbSocietes: 0,
      tmi: "30", revenuFiscalReference: "50000", impotRevenu: "5000", capaciteEpargne: true, nbObjectifs: 1,
      blocsSansObjet: ["immobilier", "placementsInvestis", "epargneRetraite", "societes", "credit", "chargeRecurrente"],
    };
    const r = completudeBilan(faits as never);
    expect(r.manquants.some((m) => /alternatifs/i.test(m.libelle))).toBe(false);
  });
});
