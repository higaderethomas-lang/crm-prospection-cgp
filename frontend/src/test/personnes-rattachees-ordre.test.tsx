import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";

/* EC-06 : l'ordre des cases d'une personne rattachée est une promesse de
   mise en page ; le rendu complet de la fiche est couvert ailleurs, ici on
   garde l'ordre d'écriture dans le fichier source. */
describe("« À charge » avant « Garde alternée » et « Handicap »", () => {
  it("les trois cases sont dans cet ordre", () => {
    const source = readFileSync("src/pages/FicheClient.tsx", "utf8");
    const aCharge = source.indexOf("à charge`} />");
    const garde = source.indexOf("en garde alternée`} />");
    const handicap = source.indexOf("en situation de handicap`} />");
    expect(aCharge).toBeGreaterThan(0);
    expect(aCharge).toBeLessThan(garde);
    expect(garde).toBeLessThan(handicap);
  });
});
