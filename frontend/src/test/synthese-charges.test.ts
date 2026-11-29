import { describe, expect, it } from "vitest";
import { migrerSaisiesDAvant } from "@/pages/FicheClient";
import { syntheseCharges } from "@/lib/synthese-charges";

describe("la synthèse des charges", () => {
  const SANS_IMMO = { emprunts: 0, taxesFoncieres: 0 };
  it("additionne récurrentes et fiscalité (impôt + IFI)", () => {
    expect(syntheseCharges({ recurrentes: 12000, ...SANS_IMMO, impotRevenu: 5000, ifi: 1000, cehr: 0 }))
      .toEqual({ recurrentes: 12000, emprunts: 0, fiscales: 6000, total: 18000 });
  });
  it("la contribution sur les hauts revenus s'ajoute à la fiscalité, comme l'IFI", () => {
    expect(syntheseCharges({ recurrentes: 12000, ...SANS_IMMO, impotRevenu: 5000, ifi: 1000, cehr: 2000 }))
      .toEqual({ recurrentes: 12000, emprunts: 0, fiscales: 8000, total: 20000 });
  });
  it("taxes foncières dans les charges récurrentes, mensualités d'emprunt à part, tout au total", () => {
    expect(syntheseCharges({ recurrentes: 12000, emprunts: 18000, taxesFoncieres: 1200, impotRevenu: 6000, ifi: 0, cehr: 0 }))
      .toEqual({ recurrentes: 13200, emprunts: 18000, fiscales: 6000, total: 37200 });
  });
});

describe("la reprise des saisies d'avant", () => {
  const base = { residencePrincipaleLocataire: true, loyerRP: "800", loyerCharges: "", prevoyances: [{ attribution: "personne1", cotisationMensuelle: "50" }], prevoyanceCharges: "" };
  it("le loyer mensuel de la RP devient une ligne loyer annuelle, et s'ajoute à l'existant", () => {
    const r = migrerSaisiesDAvant({ ...base, loyerCharges: "1000" } as never, {});
    expect(r.loyerCharges).toBe("10600");
    expect(r.residencePrincipaleLocataire).toBe(false);
    expect(r.loyerRP).toBe("");
  });
  it("les cotisations de prévoyance deviennent une ligne annuelle, une seule fois", () => {
    expect(migrerSaisiesDAvant(base as never, {}).prevoyanceCharges).toBe("600");
    // Une fiche déjà enregistrée au nouveau schéma n'est plus reprise.
    expect(migrerSaisiesDAvant(base as never, { prevoyanceCharges: "" }).prevoyanceCharges).toBe("");
  });
});
