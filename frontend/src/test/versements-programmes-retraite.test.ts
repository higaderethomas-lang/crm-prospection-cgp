/**
 * Les versements programmés déjà en place sous la capacité d'épargne, et les
 * revenus du foyer à la retraite.
 */
import { describe, expect, it } from "vitest";

import { mentionVersementsEnPlace, versementsProgrammes } from "@/lib/versements-en-place";
import { estRevenuDuPatrimoine, revenusDuFoyerALaRetraite } from "@/lib/revenus-retraite";
import { montantEnNombre } from "@/lib/formats";

const espaces = (s: string | null) => (s ?? "").replace(/[\u202f\xa0]/g, " ");

describe("les versements programmés des supports", () => {
  it("chaque support à versements réguliers, nommé par son type et son établissement", () => {
    const versements = versementsProgrammes([
      { type: "PER individuel", etablissement: "Assureur Exemple", versementMensuel: "200", versementsReguliers: "oui" },
      { type: "Assurance-vie", etablissement: "", versementMensuel: "50" },
      { type: "PEA", etablissement: "Banque Exemple", versementMensuel: "" },
    ], montantEnNombre);
    expect(versements).toEqual([
      { libelle: "PER individuel Assureur Exemple", montant: 200 },
      { libelle: "Assurance-vie", montant: 50 },
    ]);
  });

  it("un placement alternatif n'a pas de versements à l'écran : il n'en remonte pas", () => {
    expect(versementsProgrammes([
      { type: "Crypto-actifs", etablissement: "", versementMensuel: "100", bloc: "alternatifs" },
    ], montantEnNombre)).toEqual([]);
  });

  /* Plus de « dont » ni de deux « : »
     de suite derrière le prénom ; le détail entre parenthèses. */
  it("la mention : « 250 €/mois déjà en place (PER Assureur Exemple 200 €, Assurance-vie 50 €) »", () => {
    expect(espaces(mentionVersementsEnPlace([
      { libelle: "PER Assureur Exemple", montant: 200 },
      { libelle: "Assurance-vie", montant: 50 },
    ]))).toBe("250 €/mois déjà en place (PER Assureur Exemple 200 €, Assurance-vie 50 €)");
  });

  it("un seul support : son montant ne se répète pas", () => {
    const mention = espaces(mentionVersementsEnPlace([{ libelle: "Assurance-vie Assureur Exemple", montant: 50 }]));
    expect(mention).toBe("50 €/mois déjà en place (Assurance-vie Assureur Exemple)");
    expect(mention).not.toMatch(/dont|:/);
  });

  it("aucun versement programmé : pas de mention", () => {
    expect(mentionVersementsEnPlace([])).toBeNull();
  });
});

type Detail = Parameters<typeof revenusDuFoyerALaRetraite>[0]["details"][number];
/** Un détail au format de la synthèse : le net du revenu (`netDuRevenu`)
 *  et sa récurrence (`detailLigne`). */
const detail = (categorie: string, montant: number, origine?: "bien_locatif", recurrent = true): Detail => ({
  ligne: { categorie, origine },
  net: montant,
  recurrent,
});

describe("les revenus du foyer à la retraite", () => {
  it("revenus du patrimoine : fonciers, mobiliers (dividendes, intérêts), meublé, loyers remontés d'un bien", () => {
    expect(estRevenuDuPatrimoine({ categorie: "fonciers" })).toBe(true);
    expect(estRevenuDuPatrimoine({ categorie: "rcm_dividendes" })).toBe(true);
    expect(estRevenuDuPatrimoine({ categorie: "rcm_interets" })).toBe(true);
    expect(estRevenuDuPatrimoine({ categorie: "location_meubles" })).toBe(true);
    expect(estRevenuDuPatrimoine({ categorie: "bic", origine: "bien_locatif" })).toBe(true);
    // Une activité s'arrête à la retraite ; une plus-value n'est pas récurrente.
    expect(estRevenuDuPatrimoine({ categorie: "bic" })).toBe(false);
    expect(estRevenuDuPatrimoine({ categorie: "traitements_salaires" })).toBe(false);
    expect(estRevenuDuPatrimoine({ categorie: "pensions_retraites" })).toBe(false);
    expect(estRevenuDuPatrimoine({ categorie: "plus_values" })).toBe(false);
  });

  it("(pensions + revenus du patrimoine) / 12, comparés aux revenus actuels du foyer", () => {
    // Actuels : 60 000 de salaires + 12 000 de fonciers = 72 000 €/an, soit 6 000 €/mois.
    // Retraite : 24 000 + 12 000 de pensions + 12 000 de fonciers = 48 000 €/an, soit 4 000 €/mois.
    const r = revenusDuFoyerALaRetraite({
      details: [detail("traitements_salaires", 60000), detail("fonciers", 12000, "bien_locatif")],
      pensions: ["24 000", "12000"],
    });
    expect(r).not.toBeNull();
    expect(r!.mensuel).toBeCloseTo(4000);
    expect(r!.ecartPct).toBeCloseTo(-33.333, 2);
  });

  it("comparés aux revenus RÉCURRENTS : une plus-value ou un revenu exceptionnel ne gonfle pas la baisse", () => {
    // Actuels récurrents : 60 000 de salaires + 12 000 de fonciers = 72 000 €/an.
    // La plus-value de 24 000 (non récurrente) en sort : -33,3 %, pas -48,5 % (51 000 sur 99 000).
    // Un foncier marqué non récurrent (3 000) ne compte ni aujourd'hui ni à la retraite.
    const r = revenusDuFoyerALaRetraite({
      details: [
        detail("traitements_salaires", 60000), detail("fonciers", 12000, "bien_locatif"),
        detail("plus_values", 24000, undefined, false), detail("fonciers", 3000, undefined, false),
      ],
      pensions: ["24000", "12000"],
    });
    expect(r!.mensuel).toBeCloseTo(4000);
    expect(r!.ecartPct).toBeCloseTo(-33.333, 2);
  });

  it("les allocations sortent des revenus actuels : elles s'arrêtent avant la retraite", () => {
    // Actuels : 60 000 de salaires + 12 000 de fonciers = 72 000 €/an ; les 6 000
    // d'allocations (prestations sociales) n'y entrent pas : -33,3 %, pas -38,5 % (48 000 / 78 000).
    const r = revenusDuFoyerALaRetraite({
      details: [
        detail("traitements_salaires", 60000), detail("fonciers", 12000, "bien_locatif"),
        detail("prestations_sociales", 6000),
      ],
      pensions: ["24000", "12000"],
    });
    expect(r!.mensuel).toBeCloseTo(4000);
    expect(r!.ecartPct).toBeCloseTo(-33.333, 2);
  });

  /* La ligne reste, mais le pourcentage comparerait
     les deux salaires d'aujourd'hui à une seule pension (-57,9 % au lieu de
     -36,5 %) ; il attend que chaque membre ait sa pension, et la ligne dit qui. */
  it("une seule pension saisie : la ligne reste, nomme la pension à saisir, sans pourcentage", () => {
    const r = revenusDuFoyerALaRetraite({
      details: [detail("traitements_salaires", 48000)],
      pensions: ["24000", ""],
      noms: ["Wilfrid", "Susan"],
    });
    expect(r!.mensuel).toBeCloseTo(2000);
    expect(r!.ecartPct).toBeNull();
    expect(r!.manquantes).toEqual(["Susan"]);
  });

  it("toutes les pensions saisies : le pourcentage revient, rien ne manque", () => {
    const r = revenusDuFoyerALaRetraite({
      details: [detail("traitements_salaires", 48000)],
      pensions: ["24000", "6000"],
      noms: ["Wilfrid", "Susan"],
    });
    expect(r!.ecartPct).toBeCloseTo(-37.5);
    expect(r!.manquantes).toEqual([]);
  });

  it("aucune pension saisie : pas de ligne", () => {
    expect(revenusDuFoyerALaRetraite({ details: [detail("traitements_salaires", 48000)], pensions: ["", " "] })).toBeNull();
  });

  it("sans revenus actuels, le montant se dit sans écart", () => {
    const r = revenusDuFoyerALaRetraite({ details: [], pensions: ["18000"] });
    expect(r!.mensuel).toBeCloseTo(1500);
    expect(r!.ecartPct).toBeNull();
  });
});

describe("la mention se recompte", () => {
  it("trois lignes de 33,33 € somment le total, au centime", () => {
    expect(espaces(mentionVersementsEnPlace([
      { libelle: "A", montant: 33.33 }, { libelle: "B", montant: 33.33 }, { libelle: "C", montant: 33.33 },
    ]))).toBe("99,99 €/mois déjà en place (A 33,33 €, B 33,33 €, C 33,33 €)");
  });
  it("0,40 € ne se lit pas « 0 € »", () => {
    expect(espaces(mentionVersementsEnPlace([{ libelle: "Livret", montant: 0.4 }])))
      .toBe("0,40 €/mois déjà en place (Livret)");
  });
});
