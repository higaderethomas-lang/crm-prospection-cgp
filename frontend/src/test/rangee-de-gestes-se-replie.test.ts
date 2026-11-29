/**
 * UNE RANGÉE DE GESTES SE REPLIE DANS SA CARTE.
 *
 * À 390 px, une rangée `flex-wrap` qui porte aussi `shrink-0` pousse
 * « Contrôler » et « Télécharger » hors de l'écran, et la fiche entière
 * défile : un élément flex qui ne rétrécit pas garde sa largeur entière,
 * son `flex-wrap` intérieur n'a donc jamais rien à replier.
 *
 * jsdom ne mesure rien : ce verrou lit la combinaison dans le code. `sm:shrink-0`
 * reste permis, il ne vaut qu'au-dessus de 640 px.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

function fichiers(dossier: string): string[] {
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

/* Les deux classes dans une même chaîne (guillemets ou gabarit), sans préfixe
   de largeur devant `shrink-0` : on compare des JETONS, pas des sous-chaînes. */
function shrinkEtWrap(ligne: string): boolean {
  for (const m of ligne.matchAll(/["`]([^"`]*)["`]/g)) {
    const jetons = m[1].split(/\s+/);
    if (jetons.includes("shrink-0") && jetons.includes("flex-wrap")) return true;
  }
  return false;
}

describe("une rangée de gestes ne déborde pas de sa carte", () => {
  it("aucun `flex-wrap` n'est annulé par un `shrink-0`", () => {
    const trouves: string[] = [];
    for (const chemin of fichiers(racineSrc)) {
      readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i) => {
        if (shrinkEtWrap(ligne)) trouves.push(`${chemin.slice(racineSrc.length + 1)} l.${i + 1}`);
      });
    }
    expect(trouves).toEqual([]);
  });

  it("le motif reconnaît la forme retirée, et laisse passer le palier `sm:`", () => {
    expect(shrinkEtWrap('<span className="flex shrink-0 flex-wrap items-center">')).toBe(true);
    expect(shrinkEtWrap('<span className="shrink-0 flex flex-wrap">')).toBe(true);
    expect(shrinkEtWrap("<span className={`flex shrink-0 flex-wrap ${x}`}>")).toBe(true);
    expect(shrinkEtWrap('<div className="flex flex-wrap items-center gap-2 sm:shrink-0">')).toBe(false);
    expect(shrinkEtWrap('<span className="flex min-w-0 flex-wrap items-center">')).toBe(false);
  });
});
