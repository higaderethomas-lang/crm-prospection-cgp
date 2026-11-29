import { describe, expect, it } from "vitest";

import { ageDepuis } from "@/lib/age";

const JOUR = new Date(2026, 10, 5);

describe("l'âge calculé", () => {
  it("compte l'anniversaire de l'année", () => {
    expect(ageDepuis("05/11/1980", JOUR)).toBe(46);
    expect(ageDepuis("06/11/1980", JOUR)).toBe(45);
    expect(ageDepuis("1980-11-05", JOUR)).toBe(46);
  });

  it("admet une année seule", () => {
    expect(ageDepuis("2016", JOUR)).toBe(10);
  });

  it("une date illisible ou future n'a pas d'âge", () => {
    expect(ageDepuis("", JOUR)).toBeNull();
    expect(ageDepuis("31/02/2000", JOUR)).toBeNull();
    expect(ageDepuis("2030", JOUR)).toBeNull();
    expect(ageDepuis("1800", JOUR)).toBeNull();
  });
});
