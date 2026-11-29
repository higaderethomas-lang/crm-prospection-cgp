/**
 * Le document s'appelle « rapport d'adéquation », pas « déclaration ».
 * Aucun libellé de l'écran ne dit « déclaration d'adéquation », ni les
 * états de la carte (« Déclaration prête », « en signature », « signée »),
 * ni les titres de l'atelier et de l'aperçu. Le test lit les sources : un
 * libellé revenu par un merge ou une copie se voit ici.
 *
 * Le nom suit le cabinet et le titre des niveaux 2 et 3 existe : il vient
 * du SERVEUR (`/moi`, `nom_rapport`), jamais écrit en dur dans une source
 * du front.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const RACINE = join(__dirname, "..");

function sources(dossier: string): string[] {
  return readdirSync(dossier).flatMap((nom) => {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) {
      return nom === "test" ? [] : sources(chemin);
    }
    return /\.(ts|tsx)$/.test(nom) ? [chemin] : [];
  });
}

const INTERDITS = [
  /d[ée]claration d['’]ad[ée]quation/i,
  /d[ée]claration (pr[êe]te|en signature|sign[ée]e)/i,
  /(relire|modifier|aper[cç]u de) la d[ée]claration/i,
];

describe("Le vocabulaire du rapport d'adéquation", () => {
  it("aucune source de l'écran ne dit plus « déclaration d'adéquation »", () => {
    const fautifs = sources(RACINE).flatMap((chemin) => {
      const texte = readFileSync(chemin, "utf8");
      return INTERDITS.some((motif) => motif.test(texte))
        ? [chemin.slice(RACINE.length + 1)]
        : [];
    });
    expect(fautifs).toEqual([]);
  });
});
