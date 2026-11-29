/**
 * Le contrat d'un enfant,
 * l'attribution vide lue « Commun » et « Autre » dans les
 * disponibilités.
 */
import { describe, expect, it } from "vitest";

import { TYPES_PAR_BLOC, blocDuPlacement } from "@/lib/bilan-patrimoine";
import { cleEnfant, enfantDeLAttribution, estAttributionEnfant } from "@/lib/detenteur";
import {
  cibleAttribution, contexteAttribution, defaultFiche, titulaireDepuisAttribution,
} from "@/pages/FicheClient";

const GISELE = "g1";
const PIERRE = "p1";
const MEMBRES = [
  { personne_id: GISELE, prenom: "Gisèle", nom: "Weber", civilite: "Mme", revenu_annuel: "" },
  { personne_id: PIERRE, prenom: "Pierre", nom: "Weber", civilite: "M.", revenu_annuel: "" },
];
const ENFANTS = [
  { id: "e1", prenom: "Bastien", anneeNaissance: "2015-04-02", aCharge: true },
  { id: "e2", prenom: "Wilfrid", anneeNaissance: "2018-09-10", aCharge: true },
];
const fiche = { ...defaultFiche, enfants: ENFANTS };

describe("attribution vide", () => {
  it("se lit « Commun », jamais la civilité « Mme »", () => {
    expect(cibleAttribution("" as never, contexteAttribution(defaultFiche, MEMBRES))).toBe("Commun");
    expect(cibleAttribution("" as never, contexteAttribution({
      ...defaultFiche, personne1: { ...defaultFiche.personne1, civilite: "Mme" },
    }))).toBe("Commun");
  });
});

describe("le contrat d'un enfant, `enfant:<id>`", () => {
  it("la clé ancre sur l'identifiant de l'enfant", () => {
    expect(cleEnfant("e2")).toBe("enfant:e2");
    expect(estAttributionEnfant("enfant:e2")).toBe(true);
    expect(estAttributionEnfant("enfant:")).toBe(false);
    expect(estAttributionEnfant("personne:e2")).toBe(false);
    expect(enfantDeLAttribution("enfant:e2", ENFANTS)?.prenom).toBe("Wilfrid");
  });

  it("désigne l'enfant, sur un foyer comme sur une fiche seule, jamais Madame ni Monsieur", () => {
    expect(cibleAttribution("enfant:e1", contexteAttribution(fiche, MEMBRES))).toBe("enfant:e1");
    expect(cibleAttribution("enfant:e1", contexteAttribution(fiche))).toBe("enfant:e1");
  });

  it("un enfant retiré ou réordonné ne passe pas son contrat à un autre", () => {
    // Wilfrid passe en tête, Bastien est retiré : le contrat de Bastien ne désigne plus personne.
    const apres = { ...fiche, enfants: [ENFANTS[1]] };
    expect(cibleAttribution("enfant:e1", contexteAttribution(apres, MEMBRES))).toBeNull();
    expect(cibleAttribution("enfant:e2", contexteAttribution(apres, MEMBRES))).toBe("enfant:e2");
  });

  it("ne donne aucun titulaire de crédit (le défaut de l'appelant reste)", () => {
    expect(titulaireDepuisAttribution("enfant:e1", contexteAttribution(fiche, MEMBRES), GISELE, PIERRE)).toBeUndefined();
  });
});

describe("« Autre » dans les disponibilités", () => {
  it("le menu Type le propose", () => {
    expect(TYPES_PAR_BLOC.disponibilites).toContain("Autre");
  });

  it("une ligne « Autre » reste dans son bloc ; une d'avant sans bloc reste un support financier", () => {
    expect(blocDuPlacement({ type: "Autre", bloc: "disponibilites" })).toBe("disponibilites");
    expect(blocDuPlacement({ type: "Autre" })).toBe("investie");
  });
});
