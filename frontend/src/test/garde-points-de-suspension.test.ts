/**
 * UN SEUL SIGNE DE SUSPENSION DANS LES CHAMPS.
 *
 * Relevé : 24 placeholders écrivaient « … » (le caractère), 13 « ... » (trois
 * points), parfois sur le même écran (« Rechercher... » à côté de
 * « Chargement des propositions… »). Les treize sont passés au
 * caractère ; ce garde les y tient. Une adresse d'exemple (`https://...`)
 * n'est pas une suspension : elle garde ses points.
 *
 * ÉTENDU AUX LIBELLÉS : 54 textes
 * d'attente (« Chargement... », « Enregistrement... », « Recherche... »)
 * échappaient au garde, qui ne lisait que les placeholders ; la fiche client
 * montrait « Chargement... » et « Chargement… » selon la carte. Un mot suivi
 * de trois points en fin de chaîne ou de texte JSX est une suspension
 * affichée ; les commentaires et l'opérateur de décomposition (`...x`) n'en
 * sont pas.
 *
 * AU MILIEU D'UN TEXTE : « prévoyance...) »,
 * « héritage... : » ou « transports propres...). » passaient, le garde ne
 * lisant que la fin de chaîne. Un mot suivi de trois points puis d'une
 * parenthèse, d'un point, d'une virgule, d'un point-virgule ou d'une
 * ponctuation double est aussi une suspension affichée.
 *
 * SEULS : « (10/01/2027)... » au résumé de
 * Mon cabinet venait d'une chaîne « ... » seule, collée au texte voisin ; ni
 * précédée d'une lettre, elle échappait au garde. Trois autres textes
 * d'attente aussi.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** Le code de l'app : ni les tests, ni `components/ui` (shadcn livré). */
function fichiersDuCode(dossier = racineSrc, extensions = [".tsx"]): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (entree.name === "test" || entree.name === "ui") continue;
      trouves.push(...fichiersDuCode(chemin, extensions));
    } else if (extensions.some((ext) => entree.name.endsWith(ext))) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

describe("points de suspension des champs", () => {
  it("aucun placeholder n'écrit « ... » à la place de « … »", () => {
    const fautifs = fichiersDuCode().flatMap((chemin) =>
      [...readFileSync(chemin, "utf8").matchAll(/placeholder="([^"]*\.\.\.)"/g)]
        .map((m) => m[1])
        .filter((texte) => !/^https?:\/\//.test(texte))
        .map((texte) => `${relative(racineSrc, chemin)} : ${texte}`),
    );
    expect(fautifs).toEqual([]);
  });

  it("aucun libellé affiché n'écrit « ... » à la place de « … »", () => {
    const commentaire = /^\s*(\/\/|\*|\/\*|\{\/\*)/;
    const suspension = /\p{L}\.\.\.(["'`<).,;]|\s[:;!?]|\s*$)/u;
    const fautifs = fichiersDuCode(racineSrc, [".tsx", ".ts"]).flatMap((chemin) =>
      readFileSync(chemin, "utf8")
        .split("\n")
        .map((ligne, i) => ({ ligne, n: i + 1 }))
        .filter(({ ligne }) => !commentaire.test(ligne) && suspension.test(ligne))
        .map(({ ligne, n }) => `${relative(racineSrc, chemin)}:${n} : ${ligne.trim()}`),
    );
    expect(fautifs).toEqual([]);
  });

  it("aucune chaîne affichée ne se réduit à « ... »", () => {
    const commentaire = /^\s*(\/\/|\*|\/\*|\{\/\*)/;
    const seuls = /(["'`])\.\.\.\1/;
    const fautifs = fichiersDuCode(racineSrc, [".tsx", ".ts"]).flatMap((chemin) =>
      readFileSync(chemin, "utf8")
        .split("\n")
        .map((ligne, i) => ({ ligne, n: i + 1 }))
        .filter(({ ligne }) => !commentaire.test(ligne) && seuls.test(ligne))
        .map(({ ligne, n }) => `${relative(racineSrc, chemin)}:${n} : ${ligne.trim()}`),
    );
    expect(fautifs).toEqual([]);
  });
});
