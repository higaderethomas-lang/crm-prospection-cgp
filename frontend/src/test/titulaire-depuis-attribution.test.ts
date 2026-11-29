/**
 * L'attribution d'un bien devient un titulaire de crédit, par IDENTITÉ.
 *
 * Le titulaire d'un crédit rattaché à un bien ne doit pas naître « Les deux ».
 * Traduire par RANG DE FOYER serait faux aussi : sur la fiche du membre non
 * porteur, un bien de la personne ouverte donnerait `personne2`, le crédit
 * naîtrait au nom du conjoint. Les positions de crédit sont relatives à la
 * fiche OUVERTE ; c'est ce que ces cas verrouillent, des deux côtés du
 * foyer.
 */
import { describe, expect, it } from "vitest";

import {
  contexteAttribution, defaultFiche, titulaireDepuisAttribution,
} from "@/pages/FicheClient";

const GISELE = "g1"; // porteuse du bilan, en tête de l'ordre du FOYER
const PIERRE = "p1";

const MEMBRES = [
  {
    personne_id: GISELE, prenom: "Gisèle", nom: "Weber",
    civilite: "Mme", revenu_annuel: "45000",
  },
  {
    personne_id: PIERRE, prenom: "Pierre", nom: "Weber",
    civilite: "M.", revenu_annuel: "65000",
  },
];

const ctx = contexteAttribution(defaultFiche, MEMBRES);

describe("titulaireDepuisAttribution, sur un foyer nommé", () => {
  it("le bien de la personne OUVERTE donne personne1, même second du foyer", () => {
    // Fiche de Pierre : il est rang 1 du foyer, mais premier bloc de SA
    // fiche. Par rang, ce cas rendait personne2 - l'inversion attrapée.
    expect(
      titulaireDepuisAttribution(`personne:${PIERRE}`, ctx, PIERRE, GISELE),
    ).toBe("personne1");
  });

  it("le bien du conjoint donne personne2, des deux côtés", () => {
    expect(
      titulaireDepuisAttribution(`personne:${PIERRE}`, ctx, GISELE, PIERRE),
    ).toBe("personne2");
    expect(
      titulaireDepuisAttribution(`personne:${GISELE}`, ctx, PIERRE, GISELE),
    ).toBe("personne2");
  });

  it("une position héritée suit l'ordre du foyer puis se résout par identité", () => {
    // `cibleAttribution` traduit « personne2 » en membre de rang 1 du
    // foyer (Pierre) ; sur la fiche de Pierre, c'est personne1.
    expect(
      titulaireDepuisAttribution("personne2", ctx, PIERRE, GISELE),
    ).toBe("personne1");
  });

  it("Commun donne foyer, et l'introuvable ne devine pas", () => {
    expect(
      titulaireDepuisAttribution("Commun", ctx, GISELE, PIERRE),
    ).toBe("foyer");
    expect(
      titulaireDepuisAttribution("personne:parti", ctx, GISELE, PIERRE),
    ).toBeUndefined();
  });
});
