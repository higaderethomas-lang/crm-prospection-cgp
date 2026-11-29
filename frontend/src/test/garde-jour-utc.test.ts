/**
 * Verrou du jour UTC.
 *
 * `new Date().toISOString().slice(0, 10)` rend le jour d'UTC, pas celui du
 * poste : entre minuit et 2 h à Paris, c'est la veille. Les sites ont été
 * corrigés un par un (`lib/date-locale.ts`, `isoAujourdhui` et
 * `isoDepuisDate`) ; ce verrou empêche la rechute, code ET tests, puisque les
 * rouges de minuit en CI venaient aussi des tests.
 *
 * Les quatre écritures du même geste : `.slice(0, 10)`, `.substring(0, 10)`,
 * `.substr(0, 10)`, `.split("T")[0]`, y compris coupées en fin de ligne
 * (`toISOString()` puis `.slice(0, 10)` à la ligne suivante). Une ligne de
 * commentaire ne compte pas : ce dépôt documente ce qu'il a retiré.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");
const CE_FICHIER = resolve(__dirname, "garde-jour-utc.test.ts");

const JOUR_UTC =
  /toISOString\(\)\s*\.(?:slice|substring|substr)\(\s*0\s*,\s*10\s*\)|toISOString\(\)\s*\.split\(\s*["'`]T["'`]\s*\)/g;

const COMMENTAIRE = /^\s*(\/\/|\*|\/\*)/;

function fichiers(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) trouves.push(...fichiers(chemin));
    else if (/\.tsx?$/.test(entree.name) && chemin !== CE_FICHIER) trouves.push(chemin);
  }
  return trouves;
}

function sitesJourUtc(): string[] {
  const sites: string[] = [];
  for (const chemin of fichiers()) {
    const code = readFileSync(chemin, "utf-8")
      .split("\n")
      .filter((ligne) => !COMMENTAIRE.test(ligne))
      .join("\n");
    for (const m of code.matchAll(JOUR_UTC)) {
      sites.push(`${chemin.slice(racineSrc.length + 1)} : ${m[0].replace(/\s+/g, "")}`);
    }
  }
  return sites;
}

describe("aucun jour ne se lit en UTC", () => {
  it("zéro toISOString() tronqué au jour dans src/", () => {
    const sites = sitesJourUtc();
    if (sites.length > 0) {
      throw new Error(
        `${sites.length} jour(s) lu(s) en UTC, la veille entre minuit et 2 h à Paris. `
        + `Utiliser isoAujourdhui() ou isoDepuisDate(d) de lib/date-locale.ts. `
        + `À corriger : ${sites.join(" ; ")}.`,
      );
    }
    expect(sites).toEqual([]);
  });

  it("le motif reconnaît les quatre écritures, coupées ou non", () => {
    const echantillons = [
      "new Date().toISOString().slice(0, 10)",
      "d.toISOString().substring(0,10)",
      "d.toISOString().substr(0, 10)",
      'd.toISOString().split("T")[0]',
      "d.toISOString()\n      .slice(0, 10)",
    ];
    for (const e of echantillons) expect(e.match(JOUR_UTC)).not.toBeNull();
    expect("d.toISOString()".match(JOUR_UTC)).toBeNull();
  });
});
