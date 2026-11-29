/**
 * Verrou : une classe `typo-*` posée sur un composant shadcn qui fixe déjà
 * la même propriété ne fait rien.
 *
 * Les `typo-*` vivent dans `@layer components` (`index.css`), donc AVANT les
 * utilities dans la feuille compilée, à spécificité égale : le `text-xs` du
 * Badge, le `text-sm` du Button et du Label l'emportent (sur la sortie de
 * `tailwindcss`, `.typo-micro` précède `.text-xs`). Un Badge ou un Button en
 * `typo-micro` rendrait 12 ou 14 px au lieu de 10 ; un Label en
 * `typo-caption`, 14 px au lieu de 12.
 *
 * Le remède est l'utility (`text-xs`), que `cn` (tailwind-merge)
 * substitue à celle du composant. Ne sont tolérées que les paires où la
 * `typo-*` répète ce que le composant pose déjà.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** Composants shadcn qui fixent taille, graisse ou couleur du texte. */
const COMPOSANTS = ["Badge", "Button", "Label", "CardDescription", "CardTitle"];

/** Paires sans effet mais sans conflit : la `typo-*` redit le composant. */
const TOLEREES = new Set(["CardTitle typo-card-title", "Label typo-body"]);

function fichiers(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (entree.name === "test" || entree.name === "ui") continue;
      trouves.push(...fichiers(chemin));
    } else if (entree.name.endsWith(".tsx")) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

/* Une balise ouvrante sur plusieurs lignes, accolades imbriquées sur deux
   niveaux et flèches `=>` comprises. */
const BALISE = new RegExp(
  `<(${COMPOSANTS.join("|")})\\b((?:[^<>{}]|=>|\\{(?:[^{}]|\\{[^{}]*\\})*\\})*?)>`,
  "g",
);

function sitesPerdants(): string[] {
  const sites: string[] = [];
  for (const chemin of fichiers()) {
    const source = readFileSync(chemin, "utf-8");
    for (const m of source.matchAll(BALISE)) {
      for (const typo of new Set(m[2].match(/typo-[\w-]+/g) ?? [])) {
        if (TOLEREES.has(`${m[1]} ${typo}`)) continue;
        const ligne = source.slice(0, m.index).split("\n").length;
        sites.push(`${chemin.slice(racineSrc.length + 1)}:${ligne} <${m[1]}> ${typo}`);
      }
    }
  }
  return sites;
}

describe("aucune classe typo-* ne perd contre un composant shadcn", () => {
  it("zéro typo-* en conflit sur Badge, Button, Label, CardDescription, CardTitle", () => {
    const sites = sitesPerdants();
    if (sites.length > 0) {
      throw new Error(
        `${sites.length} classe(s) typo-* sans effet : l'utility du composant gagne. `
        + `Écrire l'utility (text-xs). À corriger : ${sites.join(" ; ")}.`,
      );
    }
    expect(sites).toEqual([]);
  });
});
