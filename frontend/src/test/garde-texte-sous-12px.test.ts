/**
 * Verrou : pas de texte sous 12 px écrit à la main, pour que tout reste aéré.
 *
 * Les tailles arbitraires sous 12 px (`text-[0.6875rem]`,
 * `text-[10px]`, `text-[11px]`, `text-[0.5625rem]`, `text-[10.5px]`,
 * `text-[11.5px]`) échappent à la garde
 * `garde-typo-contre-shadcn`, qui ne lit que les `typo-*`. Le corps de texte le
 * plus petit du produit est `text-xs` (12 px, `.typo-micro` compris).
 *
 * Toute taille arbitraire `text-[Npx]` ou `text-[Nrem]` sous 12 px, dans les
 * `.ts`/`.tsx` hors tests et dans `index.css`, est refusée, sauf si la ligne
 * porte le commentaire `/* typo-micro : <motif> *\/`. Motifs admis :
 * pastille (un compteur dans une bulle), axe (étiquette d'un graphique
 * dense), exposant, libellé de KPI. Dans `index.css`, seule la définition de
 * `.typo-kpi-label` (11 px voulus) est admise sans commentaire.
 *
 * raccourci: les `fontSize` des SVG (graphiques, schéma de groupe) ne sont
 * pas relevés ; plusieurs sont sous 12 px (axes, mais aussi des étiquettes
 * de valeur). Upgrade : relever `fontSize` avec la même règle.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

const MOTIFS = ["pastille", "axe", "exposant", "libellé de KPI"];

function fichiers(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (entree.name === "test") continue;
      trouves.push(...fichiers(chemin));
    } else if (/\.tsx?$/.test(entree.name) && !/\.test\.tsx?$/.test(entree.name)) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

const TAILLE = /text-\[(\d*\.?\d+)(px|rem)\]/g;

function petitesTailles(ligne: string): string[] {
  return [...ligne.matchAll(TAILLE)]
    .filter((m) => (m[2] === "rem" ? Number(m[1]) * 16 : Number(m[1])) < 12)
    .map((m) => m[0]);
}

/** Le motif admis de la ligne, ou null. */
function motifAdmis(ligne: string): string | null {
  const motif = /typo-micro : ([^*]+?)\s*\*\//.exec(ligne)?.[1];
  return motif && MOTIFS.some((admis) => motif.startsWith(admis)) ? motif : null;
}

/** Les lignes fautives, et les exceptions admises (pour le compte). */
function relever(): { fautes: string[]; exceptions: string[] } {
  const fautes: string[] = [];
  const exceptions: string[] = [];
  const sources: [string, boolean][] = [
    ...fichiers().map((c): [string, boolean] => [c, false]),
    [join(racineSrc, "index.css"), true],
  ];
  for (const [chemin, css] of sources) {
    readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i, lignes) => {
      const petites = petitesTailles(ligne);
      if (petites.length === 0) return;
      // Dans la feuille, seuls les `@apply` comptent (les commentaires citent
      // d'anciennes classes), et `.typo-kpi-label` est l'exception voulue.
      if (css && !/^\s*@apply\b/.test(ligne)) return;
      if (css && /^\s*\.typo-kpi-label\s*\{/.test(lignes[i - 1] ?? "")) return;
      const site = `${chemin.slice(racineSrc.length + 1)}:${i + 1} ${petites.join(" ")}`;
      const motif = motifAdmis(ligne);
      if (motif) exceptions.push(`${site} (${motif})`);
      else fautes.push(site);
    });
  }
  return { fautes, exceptions };
}

describe("aucun texte sous 12 px écrit à la main", () => {
  it("toute taille arbitraire sous 12 px porte un motif typo-micro admis", () => {
    const { fautes } = relever();
    if (fautes.length > 0) {
      throw new Error(
        `${fautes.length} taille(s) sous 12 px sans motif : écrire \`text-xs\`, `
        + `ou, pour une pastille, un axe, un exposant, un libellé de KPI, `
        + `ajouter sur la ligne \`/* typo-micro : pastille */\`. À corriger : ${fautes.join(" ; ")}.`,
      );
    }
    expect(fautes).toEqual([]);
  });

  it("les exceptions restent rares", () => {
    // Plafond mesuré (cloche, anneau de complétude, carte de
    // chaleur) : une exception de plus se justifie dans la revue, pas en
    // silence.
    expect(relever().exceptions.length).toBeLessThanOrEqual(3);
  });

  it("relève les tailles sous 12 px et elles seules", () => {
    expect(petitesTailles('className="text-[0.6875rem] text-[10px] text-muted-foreground"'))
      .toEqual(["text-[0.6875rem]", "text-[10px]"]);
    expect(petitesTailles("text-[12.5px] text-[0.75rem] text-xs")).toEqual([]);
  });

  it("n'admet qu'un motif connu, sur la ligne même", () => {
    expect(motifAdmis('className="text-[0.6875rem]" /* typo-micro : pastille (compteur) */')).toBe("pastille (compteur)");
    expect(motifAdmis('className="text-[0.6875rem]" /* typo-micro : place comptée */')).toBeNull();
    expect(motifAdmis('className="text-[0.6875rem]" // typo-micro : pastille')).toBeNull();
    expect(motifAdmis('className="text-[0.6875rem]"')).toBeNull();
  });
});
