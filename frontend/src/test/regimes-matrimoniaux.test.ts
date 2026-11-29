import { describe, expect, it } from "vitest";
import { REGIMES_MATRIMONIAUX, noteRegime, regimesProposes } from "@/lib/regimes-matrimoniaux";

const libelles = (situation: string, valeur = "") =>
  regimesProposes(situation, valeur).map((r) => r.libelle);

describe("regimesProposes", () => {
  it("un couple marié ne voit que les quatre régimes du mariage retenus", () => {
    const l = libelles("Marié(e)");
    expect(l).toEqual([
      "Communauté réduite aux acquêts",
      "Communauté universelle",
      "Séparation de biens",
      "Participation aux acquêts",
    ]);
  });

  it("un régime hors de la liste retenue reste proposé quand la fiche le porte", () => {
    expect(libelles("Marié(e)", "Séparation de biens avec société d'acquêts"))
      .toContain("Séparation de biens avec société d'acquêts");
  });

  it("un couple pacsé ne voit que les deux régimes du PACS", () => {
    expect(libelles("Pacsé(e)")).toEqual(["PACS - séparation des patrimoines", "PACS - indivision"]);
  });

  it("une autre situation propose les quatre du mariage et les deux du PACS ; le référentiel n'en compte que six", () => {
    expect(libelles("Union libre")).toHaveLength(6);
    expect(REGIMES_MATRIMONIAUX).toHaveLength(6);
  });

  it("la valeur déjà en base reste proposée, même hors de la moitié filtrée", () => {
    expect(libelles("Pacsé(e)", "Séparation de biens")).toContain("Séparation de biens");
  });

  it("les quatre libellés d'origine sont gardés à l'octet", () => {
    for (const r of ["Communauté réduite aux acquêts", "Communauté universelle", "Séparation de biens", "Participation aux acquêts"]) {
      expect(REGIMES_MATRIMONIAUX.map((x) => x.libelle)).toContain(r);
    }
  });
});

describe("regimesProposes, valeur hors liste", () => {
  it("une valeur inconnue en base reste proposée telle quelle", () => {
    expect(libelles("Marié(e)", "Régime dotal")).toContain("Régime dotal");
  });
});

describe("noteRegime", () => {
  it("prévient d'un régime du mariage sur une fiche pacsée, et l'inverse", () => {
    expect(noteRegime("Pacsé(e)", "Séparation de biens")).toBe("Régime du mariage, la fiche dit Pacsé(e).");
    expect(noteRegime("Marié(e)", "PACS - indivision")).toBe("Régime du PACS, la fiche dit Marié(e).");
  });
  it("se tait quand tout concorde ou que rien n'est saisi", () => {
    expect(noteRegime("Pacsé(e)", "PACS - indivision")).toBeUndefined();
    expect(noteRegime("Union libre", "Séparation de biens")).toBeUndefined();
    expect(noteRegime("Marié(e)", "")).toBeUndefined();
  });
});
