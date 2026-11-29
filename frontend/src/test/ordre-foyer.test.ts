/**
 * Le client référent (premier membre du foyer) toujours en premier, partout.
 */
import { describe, expect, it } from "vitest";
import { dansLOrdreDuFoyer, dansLOrdreDuFoyerSurPlace, parPosition } from "@/lib/ordre-foyer";

const ROMY_PUIS_JEAN = [{ personne_id: "romy" }, { personne_id: "jean" }];

describe("dansLOrdreDuFoyer", () => {
  it("met le référent en tête, le reste (foyer, commun) après, dans son ordre", () => {
    const elements = [{ id: "jean" }, { id: "romy" }, { id: null }];
    expect(dansLOrdreDuFoyer(elements, (e) => e.id, ROMY_PUIS_JEAN).map((e) => e.id))
      .toEqual(["romy", "jean", null]);
  });
  it("sans foyer de deux, rien ne bouge", () => {
    const elements = [{ id: "jean" }, { id: "romy" }];
    expect(dansLOrdreDuFoyer(elements, (e) => e.id, [{ personne_id: "romy" }])).toEqual(elements);
    expect(dansLOrdreDuFoyer(elements, (e) => e.id, [])).toEqual(elements);
  });
  it("ne modifie pas la liste reçue", () => {
    const elements = [{ id: "jean" }, { id: "romy" }];
    dansLOrdreDuFoyer(elements, (e) => e.id, ROMY_PUIS_JEAN);
    expect(elements[0].id).toBe("jean");
  });
});

describe("dansLOrdreDuFoyerSurPlace : seules les lignes concernées se rangent, sur leurs places", () => {
  it("les lignes PER dans l'ordre du foyer, le commun après ; les autres lignes ne bougent pas", () => {
    const lignes = [
      { nom: "PER jean", id: "jean", per: true }, { nom: "Pinel", id: null, per: false },
      { nom: "PER commun", id: null, per: true }, { nom: "PER romy", id: "romy", per: true },
    ];
    expect(dansLOrdreDuFoyerSurPlace(lignes, (l) => l.per, (l) => l.id, ROMY_PUIS_JEAN).map((l) => l.nom))
      .toEqual(["PER romy", "Pinel", "PER jean", "PER commun"]);
  });
  it("sans foyer de deux, rien ne bouge", () => {
    const lignes = [{ id: "jean" }, { id: "romy" }];
    expect(dansLOrdreDuFoyerSurPlace(lignes, () => true, (l) => l.id, [])).toEqual(lignes);
  });
});

describe("parPosition : les clés positionnelles d'un document", () => {
  it("lit personne1 / personne2 contre les personnes qui les portent", () => {
    const personneDe = parPosition("jean", "romy");
    const titulaires = [{ cle: "personne1" }, { cle: "personne2" }, { cle: "foyer" }];
    expect(dansLOrdreDuFoyer(titulaires, (t) => personneDe(t.cle), ROMY_PUIS_JEAN).map((t) => t.cle))
      .toEqual(["personne2", "personne1", "foyer"]);
  });
  it("une position sans personne connue ne bouge pas", () => {
    const personneDe = parPosition("jean", null);
    expect(personneDe("personne2")).toBeNull();
    expect(personneDe("foyer")).toBeNull();
  });
});
