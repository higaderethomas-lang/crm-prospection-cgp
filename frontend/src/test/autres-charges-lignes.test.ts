import { describe, expect, it } from "vitest";
import {
  autresChargesLignesAnnuelles, chargesCourantesAnnuelles, chargesRenseignees,
} from "@/lib/bilan-precaution";

const PARAMETRES = {} as never;

describe("autant de lignes « Autre » que nécessaire", () => {
  const lignes = [
    { id: "a", libelle: "Cantine", montant: "1 200" },
    { id: "b", libelle: "Abonnements", montant: "600" },
    { id: "c", libelle: "", montant: "" },
  ];

  it("somme les lignes ajoutées", () => {
    expect(autresChargesLignesAnnuelles({ autresChargesLignes: lignes })).toBe(1800);
    expect(autresChargesLignesAnnuelles({})).toBe(0);
  });

  it("les lignes ajoutées comptent dans les charges courantes, avec la première « Autre »", () => {
    const fiche = { autresCharges: "500", autresChargesLignes: lignes };
    expect(chargesCourantesAnnuelles(fiche)).toBe(2300);
  });

  it("une charge ajoutée suffit à dire que les charges sont renseignées", () => {
    expect(chargesRenseignees({}, PARAMETRES)).toBe(false);
    expect(chargesRenseignees({ autresChargesLignes: lignes }, PARAMETRES)).toBe(true);
  });
});
