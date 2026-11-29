/**
 * Aucun jour à zéro initial devant un mois en lettres : pas de « Signé le
 * 04 sept. 2026 » quand le document du même dossier écrit « 4 septembre
 * 2026 ». Le formateur transverse (`dateMoyenne`, qui rend
 * `dateDansPhrase`) le tient ; les formatages locaux aussi.
 *
 * Garde de source : un `format(..., "dd MMM")` de date-fns ou un
 * `day: "2-digit"` posé à côté d'un mois en lettres ne passe plus. Le zéro
 * n'a sa place que sur un axe de graphe (`dateAxeGraphe`, graduations de
 * même largeur) ou dans une date chiffrée (`dateCourte`).
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const RACINE = resolve(__dirname, "..");

function sources(dossier: string): string[] {
  return readdirSync(dossier).flatMap((nom) => {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) return nom === "test" ? [] : sources(chemin);
    return /\.(ts|tsx)$/.test(nom) && !/\.test\.tsx?$/.test(nom) ? [chemin] : [];
  });
}

/** Le seul endroit où le zéro est voulu, et il le dit. */
const PERMIS = new Set(["lib/formats.ts"]);

const MOTIFS = [
  /format\([^)]*["']dd\s+MMM/,
  /day:\s*["']2-digit["'],\s*month:\s*["'](short|long)["']/,
];

describe("aucun « 04 sept. » à l'écran", () => {
  it("aucun formatage de date à zéro initial devant un mois en lettres", () => {
    const fautifs = sources(RACINE)
      .map((chemin) => relative(RACINE, chemin))
      .filter((chemin) => !PERMIS.has(chemin))
      .filter((chemin) => {
        const texte = readFileSync(join(RACINE, chemin), "utf-8");
        return MOTIFS.some((motif) => motif.test(texte));
      });
    expect(fautifs).toEqual([]);
  });
});
