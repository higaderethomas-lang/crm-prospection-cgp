import { describe, expect, it } from "vitest";
import { paysDepuisTelephone, telephoneAffiche } from "@/lib/telephone";

describe("paysDepuisTelephone", () => {
  it("indicatif à 2 chiffres (France)", () => {
    expect(paysDepuisTelephone("+33 6 39 98 24 23")).toEqual({
      iso2: "FR", nom: "France", drapeau: "🇫🇷",
    });
  });

  it("indicatif à 3 chiffres (Émirats arabes unis)", () => {
    expect(paysDepuisTelephone("+971 50 000 6818")).toEqual({
      iso2: "AE", nom: "Émirats arabes unis", drapeau: "🇦🇪",
    });
  });

  it("00 international équivaut à +", () => {
    expect(paysDepuisTelephone("0033 6 39 98 24 23")?.iso2).toBe("FR");
  });

  it("numéro local sans indicatif : France par défaut", () => {
    expect(paysDepuisTelephone("06 10 20 30 40")).toEqual({
      iso2: "FR", nom: "France", drapeau: "🇫🇷",
    });
  });

  it("indicatif inconnu ou numéro vide : null", () => {
    expect(paysDepuisTelephone("+999 123")).toBeNull();
    expect(paysDepuisTelephone("")).toBeNull();
    expect(paysDepuisTelephone(null)).toBeNull();
    expect(paysDepuisTelephone(undefined)).toBeNull();
  });

  it("plus long préfixe qui matche l'emporte (pas d'ambiguïté 2 vs 3 chiffres)", () => {
    expect(paysDepuisTelephone("+212 6 12 34 56 78")?.iso2).toBe("MA");
    expect(paysDepuisTelephone("+27 82 123 4567")?.iso2).toBe("ZA");
  });

  it("tolère espaces, points, tirets, parenthèses", () => {
    expect(paysDepuisTelephone("+33 (0)6.43.25-24 23")?.iso2).toBe("FR");
  });
});

describe("telephoneAffiche", () => {
  it("regroupe un numéro français collé par paires", () => {
    expect(telephoneAffiche("0611223302")).toBe("06 11 22 33 02");
    expect(telephoneAffiche("06.11.22.33.02")).toBe("06 11 22 33 02");
  });

  it("garde un numéro déjà regroupé à l'identique", () => {
    expect(telephoneAffiche("06 11 22 33 01")).toBe("06 11 22 33 01");
  });

  it("regroupe l'indicatif français", () => {
    expect(telephoneAffiche("+33611223302")).toBe("+33 6 11 22 33 02");
    expect(telephoneAffiche("0033 6 11 22 33 02")).toBe("+33 6 11 22 33 02");
  });

  it("ne touche ni un numéro étranger ni une saisie libre", () => {
    expect(telephoneAffiche("+971 50 000 6818")).toBe("+971 50 000 6818");
    expect(telephoneAffiche("06 11 22 33 02 poste 12")).toBe("06 11 22 33 02 poste 12");
    expect(telephoneAffiche(null)).toBe("");
  });
});
