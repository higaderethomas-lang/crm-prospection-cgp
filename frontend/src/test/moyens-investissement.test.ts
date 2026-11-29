/**
 * Le Total foyer des moyens d'investissement,
 * sur le corpus de parité partagé avec le serveur
 * (`test/corpus/cas_reference_bilan.json`, `moyens_investissement`).
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { montantEnNombre } from "@/lib/formats";
import { capaciteDuFoyer, enveloppeDuFoyer } from "@/lib/moyens-investissement";
import { partDuPatrimoineFinancier } from "@/lib/objectifs-r1";

type Cas = { nom: string; fiche: Record<string, unknown>; capacite: number | null; enveloppe: number | null };
const CAS: Cas[] = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf8"),
).moyens_investissement.cas;

type Part = { nom: string; montant: number | null; patrimoine: number; part: number | null };
const corpusDesParts: Part[] = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf8"),
).moyens_investissement.parts;

describe("« soit X % du patrimoine financier », jumeau du serveur (l'imprimé)", () => {
  it.each(corpusDesParts.map((c) => [c.nom, c] as const))("%s", (_nom, cas) => {
    expect(partDuPatrimoineFinancier(cas.montant ?? Number.NaN, cas.patrimoine)).toBe(cas.part);
  });
});

describe("le Total foyer, jumeau du serveur", () => {
  it.each(CAS.map((c) => [c.nom, c] as const))("%s", (_nom, cas) => {
    expect(capaciteDuFoyer(cas.fiche, montantEnNombre).total).toBe(cas.capacite);
    expect(enveloppeDuFoyer(cas.fiche, montantEnNombre).total).toBe(cas.enveloppe);
  });

  it("le total saisi et l'addition se lisent chacun : l'écran dit lequel fait foi", () => {
    const c = capaciteDuFoyer({
      effortEpargneMensuelPersonne1: "300", effortEpargneMensuelPersonne2: "200", effortEpargneMensuelFoyer: "1000",
    }, montantEnNombre);
    expect(c).toEqual({ addition: 500, manuel: 1000, total: 1000, ancienne: null });
  });

  it("la case commune d'avant se signale (elle n'a plus de colonne)", () => {
    expect(capaciteDuFoyer({ effortEpargneMensuel: "100", effortEpargneMensuelPersonne1: "300" }, montantEnNombre).ancienne).toBe(100);
  });
});
