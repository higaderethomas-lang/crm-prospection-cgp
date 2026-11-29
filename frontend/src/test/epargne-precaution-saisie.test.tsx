/**
 * L'épargne de précaution se SAISIT, elle ne se calcule plus.
 *
 * Plus de supports de liquidités : liquidités / compte courant, à droite
 * l'effort d'épargne mensuel, et encore à droite, au même format, l'épargne
 * de précaution avec un champ pour saisir le chiffre.
 *
 * CE QUI DISPARAÎT : un tableau qui demandait, par support, un
 * établissement, un titulaire, un solde, une disponibilité, une part
 * affectée à la précaution et une part mobilisable - pour reconstituer deux
 * chiffres que le conseiller connaît. Il n'a plus d'appelant à l'écran.
 *
 * CE QUI RESTE EN BASE : `liquiditesSupports` et les deux clés de cible.
 * Les fiches déjà remplies les portent, et une purge demanderait une
 * migration destructrice pour un gain nul.
 */
import { describe, expect, it } from "vitest";

import { CHAMPS_TROIS_CASES, defaultFiche } from "@/pages/FicheClient";

describe("L'épargne de précaution du bilan", () => {
  it("est un montant à TROIS CASES, comme ses deux voisins", () => {
    /** Même format que les liquidités et l'effort d'épargne : c'est la
     *  règle de l'écran. */
    expect(CHAMPS_TROIS_CASES).toContain("epargnePrecaution");
  });

  it("naît vide, ses trois cases comprises", () => {
    expect(defaultFiche.epargnePrecaution).toBe("");
    expect(defaultFiche.epargnePrecautionPersonne1).toBe("");
    expect(defaultFiche.epargnePrecautionPersonne2).toBe("");
  });

  it("les clés du TABLEAU RETIRÉ vivent toujours dans la fiche", () => {
    /** Rien n'est purgé : une fiche déjà remplie les porte, et les retirer
     *  du type ferait perdre la saisie au premier enregistrement. */
    expect(defaultFiche.liquiditesSupports).toEqual([]);
    expect(defaultFiche.precautionCibleMode).toBe("auto");
  });
});
