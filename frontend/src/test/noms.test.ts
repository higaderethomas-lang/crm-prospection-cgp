/**
 * Noms de famille en majuscules partout : lisibilité, pas de confusion
 * nom/prénom, notamment pour le KYC. Prénom : initiale en majuscule
 * seulement.
 * Affichage seul : le stockage reste verbatim.
 */
import { describe, expect, it } from "vitest";

import {
  deNom,
  nomComplet,
  nomCompletDepuisChaine,
  nomFamille,
  prenomAffiche,
} from "@/lib/noms";

describe("prenomAffiche", () => {
  it("met en majuscule la première lettre de chaque partie séparée par un tiret", () => {
    expect(prenomAffiche("jean-pierre")).toBe("Jean-Pierre");
  });

  it("met en majuscule la première lettre de chaque partie séparée par une espace", () => {
    expect(prenomAffiche("MARIE CLAIRE")).toBe("Marie Claire");
  });

  it("capitalise un prénom tout en minuscules", () => {
    expect(prenomAffiche("enry")).toBe("Enry");
  });

  it("préserve les accents", () => {
    expect(prenomAffiche("élodie")).toBe("Élodie");
  });

  it("l'apostrophe sépare aussi, droite ou typographique", () => {
    expect(prenomAffiche("d'arc")).toBe("D'Arc");
    expect(prenomAffiche("d’arc")).toBe("D’Arc");
  });

  it("espaces multiples ramenées à une", () => {
    expect(prenomAffiche("  marie    claire ")).toBe("Marie Claire");
  });

  it("rend une chaîne vide pour null, undefined ou vide", () => {
    expect(prenomAffiche(null)).toBe("");
    expect(prenomAffiche(undefined)).toBe("");
    expect(prenomAffiche("")).toBe("");
  });

  it("retire les espaces de bord", () => {
    expect(prenomAffiche("  tristan  ")).toBe("Tristan");
  });
});

describe("nomFamille", () => {
  it("met le nom en majuscules", () => {
    expect(nomFamille("Dupont")).toBe("DUPONT");
  });

  it("préserve les accents en majuscules", () => {
    expect(nomFamille("Chénier-Larosière")).toBe("CHÉNIER-LAROSIÈRE");
  });

  it("rend une chaîne vide pour null ou undefined", () => {
    expect(nomFamille(null)).toBe("");
    expect(nomFamille(undefined)).toBe("");
  });

  it("accents conservés", () => {
    expect(nomFamille("Lefèvre")).toBe("LEFÈVRE");
  });

  /* Rejouées sur des patronymes du roster fictif
     (de, d', du, des, le, la : même forme). */
  it("particule de tête (de, d', du, des) en minuscules s'il y a un mot après", () => {
    expect(nomFamille("de bouvier")).toBe("de BOUVIER");
    expect(nomFamille("DE BOUVIER")).toBe("de BOUVIER");
    expect(nomFamille("d'arnaud")).toBe("d'ARNAUD");
    expect(nomFamille("D’arnaud")).toBe("d’ARNAUD");
    expect(nomFamille("du boucher")).toBe("du BOUCHER");
    expect(nomFamille("des masson")).toBe("des MASSON");
  });

  it("« Le » et « La » font partie du nom", () => {
    expect(nomFamille("le dumont")).toBe("LE DUMONT");
    expect(nomFamille("la fontaine")).toBe("LA FONTAINE");
    expect(nomFamille("de la fontaine")).toBe("de LA FONTAINE");
  });

  it("pas de particule sans mot après, ni collée, ni hors tête", () => {
    expect(nomFamille("de")).toBe("DE");
    expect(nomFamille("des")).toBe("DES");
    expect(nomFamille("desmarks")).toBe("DESMARKS");
    expect(nomFamille("dupont de bouvier")).toBe("DUPONT DE BOUVIER");
  });

  it("rogné, espaces multiples ramenées à une", () => {
    expect(nomFamille("  dupont   durand ")).toBe("DUPONT DURAND");
    expect(nomFamille("   ")).toBe("");
  });
});

describe("nomComplet", () => {
  it("compose prénom + NOM", () => {
    expect(nomComplet("Anne", "Chevalier")).toBe("Anne CHEVALIER");
  });

  it("tient sans prénom (cas fréquent à l'import CSV nom seul)", () => {
    expect(nomComplet(null, "Chevalier")).toBe("CHEVALIER");
  });

  it("tient sans nom", () => {
    expect(nomComplet("Anne", null)).toBe("Anne");
  });

  it("capitalise un prénom tout en minuscules", () => {
    expect(nomComplet("enry", "Dupont")).toBe("Enry DUPONT");
  });

  it("capitalise un prénom tout en majuscules", () => {
    expect(nomComplet("HUGUES", "Masson")).toBe("Hugues MASSON");
  });
});

describe("nomCompletDepuisChaine", () => {
  it("met le nom en majuscules dans un « Prénom Nom » déjà joint", () => {
    expect(nomCompletDepuisChaine("Marie Durand")).toBe("Marie DURAND");
  });

  it("tout ce qui suit le premier mot est le nom (particule de tête en minuscules)", () => {
    expect(nomCompletDepuisChaine("Marie de La Fontaine")).toBe(
      "Marie de LA FONTAINE",
    );
  });

  it("un seul mot reste tel quel : impossible d'y séparer prénom et nom", () => {
    expect(nomCompletDepuisChaine("Durand")).toBe("Durand");
  });

  it("rend une chaîne vide pour null ou undefined", () => {
    expect(nomCompletDepuisChaine(null)).toBe("");
    expect(nomCompletDepuisChaine(undefined)).toBe("");
  });

  it("capitalise le prénom quel que soit sa casse d'origine", () => {
    expect(nomCompletDepuisChaine("JEAN Martin")).toBe("Jean MARTIN");
  });
});

describe("deNom : l'élision devant une voyelle", () => {
  it("élide devant une voyelle, accentuée ou non", () => {
    expect(deNom("Eileen RENAUD")).toBe("d'Eileen RENAUD");
    expect(deNom("Élise DUPONT")).toBe("d'Élise DUPONT");
    expect(deNom("ACME")).toBe("d'ACME");
  });

  it("garde « de » devant une consonne et devant un h aspiré", () => {
    expect(deNom("Walter MEUNIER")).toBe("de Walter MEUNIER");
    expect(deNom("Hugues MASSON")).toBe("de Hugues MASSON");
  });
});
