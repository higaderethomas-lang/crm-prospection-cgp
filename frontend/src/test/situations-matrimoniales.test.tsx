/**
 * Les situations matrimoniales, élargies.
 *
 * Cinq valeurs ne suffisaient pas : ni le concubinage, ni une séparation en
 * cours, ni un partenariat étranger n'avaient de case, et le conseiller
 * cochait « Célibataire » faute de mieux - ce qui fausse le régime
 * matrimonial autant que la transmission.
 *
 * DEUX RÈGLES QUE CES TESTS TIENNENT :
 * - on AJOUTE, on ne retire jamais : « Pacsé(e) », « Divorcé(e) » et
 *   « Veuf(ve) » sont déjà stockés sur des fiches, et un Select sans option
 *   correspondante afficherait un vide à la place de la saisie ;
 * - la liste du FRONT et le vocabulaire de l'ANALYSE disent la même chose :
 *   le registre de l'extraction rejette toute valeur hors liste, donc une
 *   valeur ajoutée d'un seul côté serait entendue puis jetée en silence.
 */
import { describe, expect, it } from "vitest";

import { SITUATIONS_MATRIMONIALES } from "@/pages/FicheClient";

describe("Les situations matrimoniales", () => {
  it("garde les cinq valeurs DÉJÀ STOCKÉES", () => {
    for (const ancienne of [
      "Célibataire", "Marié(e)", "Pacsé(e)", "Divorcé(e)", "Veuf(ve)",
    ]) {
      expect(SITUATIONS_MATRIMONIALES).toContain(ancienne);
    }
  });

  it("porte les nouvelles, dans l'ordre alphabétique du menu", () => {
    expect(SITUATIONS_MATRIMONIALES).toEqual([
      "Aucune relation",
      "Célibataire",
      "Cohabitation",
      "Décédé(e)",
      "Divorce en cours",
      "Divorcé(e)",
      "En couple",
      "Marié(e)",
      "Pacsé(e)",
      "Partenariat domestique",
      "Remarié(e)",
      "Séparé(e)",
      "Union civile",
      "Union libre",
      "Veuf(ve)",
    ]);
  });

  it("n'a AUCUN doublon de sens", () => {
    /** La liste montrée portait « Divorcé » et « Veuf » à côté de nos
     *  « Divorcé(e) » et « Veuf(ve) ». Les deux formes ensemble donneraient
     *  deux libellés pour la même chose, et le conseiller choisirait au
     *  hasard : les formes déjà en base font foi. */
    expect(SITUATIONS_MATRIMONIALES).not.toContain("Divorcé");
    expect(SITUATIONS_MATRIMONIALES).not.toContain("Veuf");
    expect(new Set(SITUATIONS_MATRIMONIALES).size).toBe(
      SITUATIONS_MATRIMONIALES.length,
    );
  });
});
