/**
 * Aucun lien mort : c'est ce que cette garde fige. Tout chemin interne écrit en
 * dur dans le front (`to="/..."`, `navigate("/...")`, `href="/..."`, `url:
 * "/..."`, `link: "/..."`, `chemin: "/..."`) doit correspondre à une route
 * déclarée dans `App.tsx`. Sans elle, une route renommée laisse des liens vers
 * `NotFound` que seul un clic découvre (`/analytics` au lieu de `/analytics-crm`,
 * par exemple).
 *
 * Garde de source : les liens construits (`cheminFiche(...)`) ont leurs
 * propres tests ; ici, seuls les littéraux.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const RACINE_SRC = resolve(__dirname, "..");

function fichiersSources(dossier: string): string[] {
  const resultats: string[] = [];
  for (const nom of readdirSync(dossier)) {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) {
      resultats.push(...fichiersSources(chemin));
    } else if (/\.tsx?$/.test(nom) && !/\.test\.tsx?$/.test(nom) && !nom.endsWith(".d.ts")) {
      resultats.push(chemin);
    }
  }
  return resultats;
}

/** Les routes NOMMÉES de `App.tsx` en expressions régulières (`:id` -> un
 *  segment, `/depot/*` -> tout dessous). La route fourre-tout `*` (NotFound)
 *  est écartée : c'est justement elle qu'un lien mort ne doit pas atteindre. */
export function routesDuRouteur(sourceApp: string, sourceAuth: string): RegExp[] {
  const chemins = [...sourceApp.matchAll(/<Route\s+path="([^"]+)"/g)]
    .map((m) => m[1])
    .filter((chemin) => chemin !== "*");
  const nouveauMotDePasse = sourceAuth.match(/CHEMIN_NOUVEAU_MOT_DE_PASSE = "([^"]+)"/);
  if (nouveauMotDePasse) chemins.push(nouveauMotDePasse[1]);
  return chemins.map((chemin) => {
    const motif = chemin
      .split("/")
      .map((segment) => (segment === "*" ? ".*" : segment.startsWith(":") ? "[^/]+" : segment))
      .join("/");
    return new RegExp(`^${motif}/?$`);
  });
}

/** Les chemins internes littéraux d'un source, sans query ni ancre. */
export function liensInternesLitteraux(source: string): string[] {
  const motifs = [
    /\bto="(\/[^"]*)"/g,
    /\bnavigate\(\s*"(\/[^"]*)"/g,
    /\bhref="(\/[^"]*)"/g,
    /\b(?:url|link|chemin):\s*"(\/[^"]*)"/g,
  ];
  const liens = new Set<string>();
  for (const motif of motifs) {
    for (const [, lien] of source.matchAll(motif)) {
      liens.add(lien.replace(/[?#].*$/, ""));
    }
  }
  return [...liens];
}

describe("liens internes : chaque chemin littéral a sa route", () => {
  const sourceApp = readFileSync(join(RACINE_SRC, "App.tsx"), "utf8");
  const sourceAuth = readFileSync(join(RACINE_SRC, "lib/auth.ts"), "utf8");
  const routes = routesDuRouteur(sourceApp, sourceAuth);

  it("lit bien le routeur", () => {
    expect(routes.length).toBeGreaterThanOrEqual(10);
    expect(routes.some((r) => r.test("/prospect/abc/fiche"))).toBe(true);
    expect(routes.some((r) => r.test("/client/abc/fiche"))).toBe(false);
  });

  it("repère un lien vers une adresse sans route (hors `*`)", () => {
    const liens = liensInternesLitteraux('<Link to="/analytics?periode=mois#haut">');
    expect(liens).toEqual(["/analytics"]);
    expect(routes.some((r) => r.test("/analytics"))).toBe(false);
    expect(routes.some((r) => r.test("/crm"))).toBe(true);
    expect(routes.some((r) => r.test("/depot/abc/nimporte"))).toBe(true);
  });

  it("aucun lien littéral ne tombe dans la route `*`", () => {
    const morts: string[] = [];
    for (const fichier of fichiersSources(RACINE_SRC)) {
      const source = readFileSync(fichier, "utf8");
      for (const lien of liensInternesLitteraux(source)) {
        if (!routes.some((r) => r.test(lien))) {
          morts.push(`${relative(RACINE_SRC, fichier)} -> ${lien}`);
        }
      }
    }
    expect(morts).toEqual([]);
  });
});
