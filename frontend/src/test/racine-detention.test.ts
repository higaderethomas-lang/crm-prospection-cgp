/**
 * QUI détient « en direct » : la règle qui désigne la racine d'une société
 * (`racineDetention`), miroir de `societes_fiche.Detenteurs.racine_de`.
 *
 * Le schéma et le tableau partaient du premier
 * membre du foyer, et la société du conjoint (`attribution: personne2`) se
 * lisait comme la sienne, à l'écran comme sur le document signé.
 *
 * Roster fictif : Paul Lefort, Gisèle Weber.
 */
import { describe, expect, it } from "vitest";

import { contexteAttribution, defaultPersonne, racineDetention, type FicheData } from "@/pages/FicheClient";

const fiche = {
  personne1: { ...defaultPersonne, civilite: "M." as const, nom: "Lefort", prenom: "Paul" },
  personne2: { ...defaultPersonne, civilite: "Mme" as const, nom: "Weber", prenom: "Gisèle" },
} as FicheData;
const MEMBRES = [
  { personne_id: "p1", prenom: "Paul", nom: "Lefort", civilite: "M.", revenu_annuel: "" },
  { personne_id: "p2", prenom: "Gisèle", nom: "Weber", civilite: "Mme", revenu_annuel: "" },
];

describe("la racine d'une société", () => {
  it("hors foyer, la personne dont on lit la fiche détient tout", () => {
    const ctx = contexteAttribution(fiche, []);
    expect(racineDetention({ attribution: "personne2" }, ctx, false, "Paul LEFORT"))
      .toEqual({ cle: "personne1", libelle: "Paul LEFORT", foyer: false, rang: 0 });
  });

  it("sur un foyer nommé, le membre que la pastille désigne, par son nom complet", () => {
    const ctx = contexteAttribution(fiche, MEMBRES);
    expect(racineDetention({ attribution: "personne:p2" }, ctx, true, "Paul LEFORT & Gisèle WEBER"))
      .toEqual({ cle: "personne:p2", libelle: "Gisèle WEBER", foyer: false, rang: 1 });
    // Une position héritée se lit contre le foyer.
    expect(racineDetention({ attribution: "personne1" }, ctx, true, "x").libelle).toBe("Paul LEFORT");
    expect(racineDetention({ attribution: "personne2" }, ctx, true, "x").libelle).toBe("Gisèle WEBER");
    // L'héritage genré se tranche sur les civilités du CRM.
    expect(racineDetention({ attribution: "Madame" }, ctx, true, "x").libelle).toBe("Gisèle WEBER");
  });

  it("commune, ou impossible à trancher : le foyer, jamais une personne devinée", () => {
    const ctx = contexteAttribution(fiche, MEMBRES);
    expect(racineDetention({ attribution: "Commun" }, ctx, true, "Paul LEFORT & Gisèle WEBER"))
      .toEqual({ cle: "foyer", libelle: "Paul LEFORT & Gisèle WEBER", foyer: true, rang: 2 });
    // Un membre parti du foyer : on ne sait pas, donc le foyer.
    expect(racineDetention({ attribution: "personne:parti" }, ctx, true, "F").foyer).toBe(true);
  });

  it("marié sans conjoint au CRM : les deux blocs d'état civil nomment", () => {
    const ctx = contexteAttribution(fiche, []);
    expect(racineDetention({ attribution: "personne2" }, ctx, true, "x").libelle).toBe("Gisèle WEBER");
    expect(racineDetention({ attribution: "Monsieur" }, ctx, true, "x").libelle).toBe("Paul LEFORT");
  });
});
