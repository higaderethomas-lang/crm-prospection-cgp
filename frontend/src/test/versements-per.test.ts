/**
 * Un PER à 200 €/mois crée une ligne « Versements
 * PER » au nom du titulaire, 2 400 € plus les versements complémentaires de
 * l'année ; une saisie du CGP prime, jamais écrasée.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import {
  attributionDeLaLigne, copieSansVersements, decalerVersementsPer, synchroniserFiche, synchroniserVersementsPer, versementsPerDeLAnnee,
  type LigneVersementsPer,
} from "@/lib/versements-per";

const PER = {
  type: "PER individuel", attribution: "personne1", versementsReguliers: "oui" as const, versementMensuel: "200",
  versementsComplementaires: [
    { montant: "1 000", date: "2026-03-15" }, { montant: "500", date: "12/06/2026" }, { montant: "3000", date: "2025-12-20" },
  ],
};

describe("le montant de l'année d'un PER", () => {
  it("200 €/mois : 2 400 €, plus les complémentaires de l'année seulement (1 000 + 500)", () => {
    expect(versementsPerDeLAnnee([PER], 2026)).toEqual([{ cle: "per:0:personne1", montant: 3900 }]);
  });

  it("sans versement programmé : les complémentaires seuls ; rien du tout : pas de ligne", () => {
    expect(versementsPerDeLAnnee([{ ...PER, versementsReguliers: "", versementMensuel: "" }], 2026)[0].montant).toBe(1500);
    expect(versementsPerDeLAnnee([{ type: "PER individuel", versementMensuel: "" }], 2026)).toEqual([]);
  });

  it("une assurance-vie ou un PERCO ne crée pas de ligne ; la clé porte le rang et le titulaire", () => {
    const av = { ...PER, type: "Assurance-vie" };
    const perco = { ...PER, type: "PERCO" };
    expect(versementsPerDeLAnnee([av, perco, { ...PER, attribution: "personne:abc", versementsComplementaires: [] }], 2026))
      .toEqual([{ cle: "per:2:personne:abc", montant: 2400 }]);
    expect(attributionDeLaLigne({ dispositif: "Versements PER", montant: "", anneeFin: "", remplace: "per:2:personne:abc" })).toBe("personne:abc");
  });
});

/* Plafonds et déductions. */
describe("la réponse « Non », une mensualité négative, le PERP", () => {
  it("« Non » aux versements programmés ignore un ancien montant mensuel resté saisi (3 900 € avant)", () => {
    expect(versementsPerDeLAnnee([{ ...PER, versementsReguliers: "non" }], 2026)).toEqual([{ cle: "per:0:personne1", montant: 1500 }]);
  });

  it("une mensualité négative est refusée : -200 €/mois ne retire rien (2 600 € avant au lieu de 5 000)", () => {
    const p = { ...PER, versementMensuel: "-200", versementsComplementaires: [{ montant: "5000", date: "2026-02-01" }] };
    expect(versementsPerDeLAnnee([p], 2026)).toEqual([{ cle: "per:0:personne1", montant: 5000 }]);
  });

  it("un PERP qui verse crée aussi sa ligne (art. 163 quatervicies, même plafond) ; PERCO, Madelin, article 83 non", () => {
    const types = ["PERP", "PERCO", "Madelin", "Article 83 (PERO)"];
    expect(versementsPerDeLAnnee(types.map((type) => ({ ...PER, type, versementsComplementaires: [] })), 2026))
      .toEqual([{ cle: "per:0:personne1", montant: 2400 }]);
  });
});

describe("la règle de recalcul", () => {
  const calcul = (montant: number, cle = "per:0:personne1") => [{ cle, montant }];

  it("crée la ligne après les déductions déjà saisies", () => {
    const autre: LigneVersementsPer = { dispositif: "Pensions alimentaires", montant: "3000", anneeFin: "" };
    expect(synchroniserVersementsPer([autre], calcul(2400))).toEqual([
      autre,
      { dispositif: "Versements PER", montant: "2400", anneeFin: "", remplace: "per:0:personne1", montantCalcule: "2400" },
    ]);
  });

  it("une ligne intacte suit le PER, et disparaît avec ses versements", () => {
    const creee = synchroniserVersementsPer([], calcul(2400));
    const suivie = synchroniserVersementsPer(creee, calcul(3600));
    expect(suivie[0]).toMatchObject({ montant: "3600", montantCalcule: "3600" });
    expect(synchroniserVersementsPer(suivie, [])).toEqual([]);
  });

  it("le montant saisi par le CGP prime : ni recalculé, ni retiré", () => {
    const [creee] = synchroniserVersementsPer([], calcul(2400));
    const modifiee = [{ ...creee, montant: "2 000" }];
    expect(synchroniserVersementsPer(modifiee, calcul(3600))).toEqual(modifiee);
    expect(synchroniserVersementsPer(modifiee, [])).toEqual(modifiee);
  });

  it("une ligne « Versements PER » saisie à la main est adoptée, pas doublée, et son montant garde la main", () => {
    const manuelle: LigneVersementsPer = { dispositif: "Versements PER", montant: "1800", anneeFin: "" };
    expect(synchroniserVersementsPer([manuelle], calcul(2400))).toEqual([{ ...manuelle, remplace: "per:0:personne1" }]);
    const adoptee = synchroniserVersementsPer([manuelle], calcul(2400));
    expect(synchroniserVersementsPer(adoptee, calcul(3600))).toBe(adoptee);
  });

  it("un placement supprimé avant le PER : la ligne modifiée n'est jamais rattachée à un autre titulaire", () => {
    // Pierre (rang 0, montant corrigé) et Gisèle (rang 1) ; le placement de Pierre est supprimé.
    const lignes = synchroniserVersementsPer([], [{ cle: "per:0:personne1", montant: 2400 }, { cle: "per:1:personne2", montant: 1200 }]);
    const corrigee = [{ ...lignes[0], montant: "1500" }, lignes[1]];
    const apres = synchroniserVersementsPer(corrigee, [{ cle: "per:0:personne2", montant: 1200 }]);
    expect(apres.map((l) => [l.remplace, l.montant])).toEqual([["per:0:personne1", "1500"], ["per:0:personne2", "1200"]]);
  });

  it("rien à changer : la même liste (aucun rendu, aucun enregistrement)", () => {
    const creee = synchroniserVersementsPer([], calcul(2400));
    expect(synchroniserVersementsPer(creee, calcul(2400))).toBe(creee);
    const vide: LigneVersementsPer[] = [];
    expect(synchroniserVersementsPer(vide, [])).toBe(vide);
  });

  it("sur une fiche : même objet quand tout est à jour", () => {
    const fiche = synchroniserFiche({ placementsFinanciers: [PER], dispositifsDeductions: [] }, 2026);
    expect(fiche.dispositifsDeductions).toHaveLength(1);
    expect(synchroniserFiche(fiche, 2026)).toBe(fiche);
  });
});

/* La clé d'une ligne repose sur le
   rang du placement ; « Dupliquer » insère la copie après l'original. */
describe("Dupliquer un PER ne crée pas de ligne « Versements PER » incohérente", () => {
  const A = { type: "PER individuel", attribution: "personne1", versementsReguliers: "oui" as const, versementMensuel: "200" };
  const B = { type: "PER individuel", attribution: "personne2", versementsReguliers: "oui" as const, versementMensuel: "100" };

  it("la copie sans versements, les lignes d'après décalées : deux lignes, celle du CGP gardée", () => {
    const avant = synchroniserFiche({ placementsFinanciers: [A, B], dispositifsDeductions: [] as LigneVersementsPer[] }, 2026);
    // Le CGP corrige la ligne du PER B : 1 000 au lieu de 1 200.
    const corrigees = avant.dispositifsDeductions!.map((l) => (l.remplace === "per:1:personne2" ? { ...l, montant: "1000" } : l));
    const apres = synchroniserFiche({
      placementsFinanciers: [A, copieSansVersements(A), B],
      dispositifsDeductions: decalerVersementsPer(corrigees, 1, 1),
    }, 2026);
    expect(apres.dispositifsDeductions!.map((l) => [l.remplace, l.montant])).toEqual([
      ["per:0:personne1", "2400"], ["per:2:personne2", "1000"],
    ]);
  });

  it("un placement qui n'est pas un PER se copie tel quel ; décaler sans ligne à bouger rend la même liste", () => {
    const av = { type: "Assurance-vie", versementMensuel: "50" };
    expect(copieSansVersements(av)).toBe(av);
    const lignes = [{ dispositif: "Versements PER", montant: "2400", anneeFin: "", remplace: "per:0:personne1" }];
    expect(decalerVersementsPer(lignes, 1, 1)).toBe(lignes);
  });
});

it("la fiche duplique un placement par ces deux règles", () => {
  const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf8");
  expect(fiche).toMatch(/const copie = copieSansVersements\(/);
  expect(fiche).toMatch(/set\("dispositifsDeductions", decalerVersementsPer\(data\.dispositifsDeductions \?\? \[\], i \+ 1, 1\)\)/);
});
