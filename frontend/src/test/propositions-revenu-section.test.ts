import { describe, expect, it } from "vitest";
import { sectionDuChampBilan } from "@/lib/champs-bilan";

describe("section d'une proposition de revenu", () => {
  it("range le revenu annuel de chaque personne dans Revenus", () => {
    expect(sectionDuChampBilan("personne1.revenuAnnuel")).toBe("revenus-charges");
    expect(sectionDuChampBilan("personne2.revenuAnnuel")).toBe("revenus-charges");
  });

  it("laisse les autres champs de la personne dans l'état civil", () => {
    expect(sectionDuChampBilan("personne1.profession")).toBe("etat-civil");
  });
});
