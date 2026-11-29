/**
 * L'identifiant stable d'un objectif : une ligne
 * de business potentiel doit pouvoir référencer UN objectif précis, ce
 * qu'un libellé recopié ne permettait pas (un libellé modifié aurait cassé
 * le lien). Même précédent que les crédits historiques
 * (`historique:{rang}`).
 */
import { describe, expect, it } from "vitest";
import { objectifVierge, reprendreObjectifs } from "@/lib/objectifs";

describe("identifiant d'un objectif", () => {
  it("un objectif neuf porte un identifiant réel, distinct à chaque appel", () => {
    const a = objectifVierge();
    const b = objectifVierge();
    expect(a.id).not.toBe("");
    expect(a.id).not.toBe(b.id);
  });

  it("reprend l'identifiant déjà écrit", () => {
    const [ligne] = reprendreObjectifs([
      { id: "obj-1", libelle: "Retraite", horizon: "", montant: "" },
    ]);
    expect(ligne.id).toBe("obj-1");
  });

  it("assigne un identifiant de repli aux lignes d'avant, fondé sur le rang", () => {
    const lignes = reprendreObjectifs([
      "Préparer la retraite",
      { libelle: "Transmettre le patrimoine", horizon: "", montant: "" },
    ]);
    expect(lignes.map((l) => l.id)).toEqual(["legacy:0", "legacy:1"]);
  });

  it("le rang du repli compte les lignes vides sautées, comme le fait le serveur", () => {
    const lignes = reprendreObjectifs([
      "Préparer la retraite",
      { libelle: "", horizon: "", montant: "" },
      { libelle: "Transmettre le patrimoine", horizon: "", montant: "" },
    ]);
    expect(lignes.map((l) => l.id)).toEqual(["legacy:0", "legacy:1", "legacy:2"]);
    // Les lignes vides SURVIVENT (saisie en cours), seul le rang du serveur
    // (qui les saute) diffère - documenté, pas testé ici (voir Tâche 4).
  });

  it("se rabat sur un identifiant local quand crypto.randomUUID est absent (contexte non sécurisé)", () => {
    const original = crypto.randomUUID;
    // `randomUUID` vit sur le prototype de `Crypto` : une propriété propre à
    // `undefined` le masque, pour simuler un contexte http non sécurisé.
    Object.defineProperty(crypto, "randomUUID", { value: undefined, configurable: true });
    try {
      const a = objectifVierge();
      const b = objectifVierge();
      expect(a.id).not.toBe("");
      expect(a.id).not.toBe(b.id);
    } finally {
      Object.defineProperty(crypto, "randomUUID", {
        value: original,
        configurable: true,
        writable: true,
      });
    }
  });
});
