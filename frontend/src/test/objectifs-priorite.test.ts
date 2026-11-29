import { describe, expect, it } from "vitest";

import { deplacerObjectif, type LigneObjectif } from "@/lib/objectifs";

const l = (id: string): LigneObjectif => ({ id, libelle: id, horizon: "", montant: "" });

describe("la priorité des objectifs", () => {
  const liste = [l("a"), l("b"), l("c")];
  it("déplace une ligne vers le haut ou vers le bas", () => {
    expect(deplacerObjectif(liste, 2, 0).map((x) => x.id)).toEqual(["c", "a", "b"]);
    expect(deplacerObjectif(liste, 0, 1).map((x) => x.id)).toEqual(["b", "a", "c"]);
  });
  it("ne change rien hors bornes", () => {
    expect(deplacerObjectif(liste, 0, 5)).toBe(liste);
    expect(deplacerObjectif(liste, 1, 1)).toBe(liste);
  });
});
