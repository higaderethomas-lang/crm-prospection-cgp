/* L'étiquette « Démarches » n'a pas d'écran de saisie. Le référentiel des
   types reste : il nomme les démarches déjà saisies. */
import { describe, expect, it } from "vitest";
import { TYPES_DEMARCHE } from "@/lib/demarches";

describe("les types de démarches", () => {
  it("propose la liste du cabinet, sans « provisionnement du compte »", () => {
    expect(TYPES_DEMARCHE.map((t) => t.code)).toEqual([
      "rachat", "transfert", "vente_immobiliere", "donation_recue", "heritage",
      "cession_entreprise_titres", "prime_indemnite", "echeance_cat",
    ]);
    expect(TYPES_DEMARCHE.map((t) => t.code)).not.toContain("provisionnement");
  });
});
