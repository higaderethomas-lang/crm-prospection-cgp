/**
 * CRM, fonctions pures : lecture des fichiers d'import, formats de date,
 * phrases des doublons.
 */
import { describe, expect, it } from "vitest";

import {
  analyserTexte, decoderTexte, FichierIllisible, lireFichierLeads,
} from "@/lib/import-leads";
import { dateDansPhrase, dateJourMois } from "@/lib/formats";
import { compte, phraseCorrespondance } from "@/lib/doublons";

/** « Lefèvre;André » tel qu'Excel l'écrit sous Windows (Windows-1252). */
const CP1252 = new Uint8Array([
  ...Array.from("Nom;Pr", (c) => c.charCodeAt(0)), 0xe9,
  ...Array.from("nom;T", (c) => c.charCodeAt(0)), 0xe9,
  ...Array.from("l", (c) => c.charCodeAt(0)), 0xe9,
  ...Array.from("phone\nLef", (c) => c.charCodeAt(0)), 0xe8,
  ...Array.from("vre;Andr", (c) => c.charCodeAt(0)), 0xe9,
  ...Array.from(";06 77 77 77 71", (c) => c.charCodeAt(0)),
]);

describe("un CSV Windows-1252 se lit avec ses accents", () => {
  it("repli sur Windows-1252 quand l'UTF-8 est invalide", () => {
    expect(decoderTexte(CP1252)).toBe("Nom;Prénom;Téléphone\nLefèvre;André;06 77 77 77 71");
  });

  it("l'UTF-8 reste de l'UTF-8, marque d'ordre ôtée", () => {
    const utf8 = new TextEncoder().encode("﻿Nom;Prénom\nLefèvre;André");
    expect(decoderTexte(utf8)).toBe("Nom;Prénom\nLefèvre;André");
  });

  it("la colonne Prénom est reconnue, les prénoms ne se perdent plus", async () => {
    const fichier = new File([CP1252], "latin.csv", { type: "text/csv" });
    const analyse = analyserTexte((await lireFichierLeads(fichier)).map((l) => l.join(";")).join("\n"));
    expect(analyse.lignes).toEqual([
      expect.objectContaining({ nom: "Lefèvre", prenom: "André", telephone: "06 77 77 77 71" }),
    ]);
  });
});

describe("un faux classeur est illisible", () => {
  it("un texte renommé en .xlsx lève FichierIllisible", async () => {
    const fichier = new File(["Nom;Téléphone\nGarnier;06 44 44 44 44"], "faux.xlsx");
    await expect(lireFichierLeads(fichier)).rejects.toBeInstanceOf(FichierIllisible);
  });
});

describe("l'analyse nomme ce qu'elle écarte", () => {
  it("motif et extrait par ligne, emails vidés comptés", () => {
    const analyse = analyserTexte([
      "Nom;Prénom;Téléphone;Email",
      ";Eugene;06 55 55 55 59;",
      "Thaler;Richard;;mauvais@",
      "Fama;Eugene;06 55 55 55 59;pas-un-mail",
    ].join("\n"));
    expect(analyse.ecartees).toEqual([
      { motif: "sans nom", extrait: "Eugene, 06 55 55 55 59" },
      { motif: "sans téléphone ni email valide", extrait: "Thaler, Richard, mauvais@" },
    ]);
    expect(analyse.nbIgnorees).toBe(2);
    expect(analyse.nbEmailsVides).toBe(1);
    expect(analyse.lignes).toEqual([expect.objectContaining({ nom: "Fama", email: undefined })]);
  });
});

describe("les dates", () => {
  it("dateJourMois ajoute l'année hors de l'année en cours", () => {
    const annee = new Date().getFullYear();
    expect(dateJourMois(`${annee}-08-13`)).toBe("13 août");
    expect(dateJourMois("2020-01-01")).toBe("1 janv. 2020");
  });

  it("dateDansPhrase écrit le premier du mois « 1er », sans zéro", () => {
    expect(dateDansPhrase("2026-10-01")).toBe("1er oct. 2026");
    expect(dateDansPhrase("2026-10-09")).toBe("9 oct. 2026");
  });
});

describe("la phrase d'un doublon", () => {
  it("nomme la fiche, son conseiller et ce qui la rapproche", () => {
    expect(phraseCorrespondance({
      personne_id: "p", nom: "Lemaire", prenom: "Daniel", statut: "prospect", archive: true,
      conseiller_nom: null, criteres: ["telephone", "nom"],
    })).toBe("Daniel LEMAIRE, prospect archivé sans conseiller (même téléphone, mêmes nom et prénom)");
  });

  it("accorde le compte", () => {
    expect(compte(1, "contact")).toBe("1 contact");
    expect(compte(3, "ligne écartée", "lignes écartées")).toBe("3 lignes écartées");
  });
});
