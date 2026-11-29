/**
 * LE VERROU DU VERT DE CHARTE.
 *
 * Une revue au navigateur des routes, en 1440 et en 390 px, a mesuré
 * **28 styles de badge** pour un produit qui en demande une poignée. La
 * famille la plus large était le vert : la charte en porte un
 * (`--marque-success`, décliné en `--marque-success-texte` pour le texte posé
 * sur son propre aplat), et des fichiers écrivaient à côté l'`emerald-*` ou
 * le `green-*` de la palette Tailwind brute.
 * CE QUE ÇA COÛTAIT, ET CE N'EST PAS UN GOÛT. Trois choses mesurées :
 *
 * 1. **Deux verts au lieu d'un.** `text-emerald-600` (#059669) et
 *    `hsl(var(--marque-success-texte))` (169 45% 30%) ne sont pas la même
 *    teinte. Un scénario gagnant, un produit « En vie » et un document signé
 *    se liraient à deux verts selon le composant qui les rend.
 * 2. **Un contraste plus faible.** `text-emerald-600` sur blanc mesure
 *    3,86:1, sous le minimum de 4,5:1 ; le jeton de charte est à 5,3:1.
 * 3. **Le mode sombre.** Les jetons de charte se redéfinissent dans `.dark`
 *    (`--marque-success-texte` y remonte à 55 % de luminosité), la constante
 *    Tailwind non : elle reste identique sur les deux fonds.
 *
 * LA SECONDE FUITE, PLUS FINE : l'ALPHA. `.marque-badge-success` pose son
 * aplat à `hsl(var(--marque-success) / 0.12)`. Un aplat posé à `/10` - deux
 * points d'écart - ferait un style vert de plus que rien d'autre ne
 * distingue. L'alpha se pose DANS le `hsl()`, comme la
 * classe, et pas en modificateur d'opacité Tailwind derrière le crochet.
 * Même règle pour les bandeaux d'alerte au jeton `--marque-warning`.
 *
 * CE QUE CE VERROU NE VOIT PAS : les autres familles de couleur brute
 * (`blue-*`, `violet-*`, `amber-*`), qui restent celles du front d'origine et
 * n'ont pas de jeton de charte en face. Le vert en a un, c'est ce qui rend la
 * règle mesurable ici.
 *
 * `components/ui/` est hors périmètre : c'est shadcn tel quel, on n'y touche pas.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** Le code de l'app : ni les tests, ni `components/ui` (shadcn tel quel). */
function fichiersDuCode(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (entree.name === "test" || entree.name === "ui") continue;
      trouves.push(...fichiersDuCode(chemin));
    } else if (/\.tsx?$/.test(entree.name)) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

/* Une classe, pas une mention : les commentaires de ce dépôt nomment les
   couleurs qu'ils ont remplacées, et les compter ferait rougir le verrou à
   chaque note ajoutée. Même parti que `toasts-sans-hote.test.ts`. */
const COMMENTAIRE = /^\s*(\/\/|\*|\/\*)/;

/** `bg-emerald-500`, `text-green-700`, `border-emerald-200`, `from-green-50`… */
const VERT_BRUT = /\b[a-z-]*(?:emerald|green|lime)-\d{2,3}\b/;

/** `bg-[hsl(var(--marque-success))]/10` : l'alpha d'un APLAT posé en
 *  modificateur Tailwind derrière le crochet, au lieu d'entrer dans le
 *  `hsl()`. Les `border-…/40` ne sont pas visés : un liseré n'est pas un
 *  aplat de badge, et sa transparence n'a pas de style de référence. */
const ALPHA_HORS_HSL = /bg-\[hsl\(var\(--marque-(?:success|gold|warning|green)\)\)\]\/\d/;

function fuites(motif: RegExp): Map<string, string[]> {
  const parFichier = new Map<string, string[]>();
  for (const chemin of fichiersDuCode()) {
    const trouves: string[] = [];
    readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i) => {
      if (motif.test(ligne) && !COMMENTAIRE.test(ligne)) {
        trouves.push(`l.${i + 1} ${(ligne.match(motif) ?? [""])[0]}`);
      }
    });
    if (trouves.length > 0) parFichier.set(chemin.slice(racineSrc.length + 1), trouves);
  }
  return parFichier;
}

/**
 * LES PLAFONDS, ET ILS NE SE RELÈVENT PAS : zéro.
 * `text-marque-success` et `bg-marque-gold/15` ne sont pas concernés : ce sont
 * des utilitaires produits depuis les jetons par `tailwind.config.ts`, donc la
 * couleur de charte, écrite autrement.
 *
 * Un rouge ici veut dire qu'une couleur verte vient d'être posée en dur à
 * côté du jeton qui la porte déjà. La réponse est le jeton :
 * `text-[hsl(var(--marque-success-texte))]` pour un texte ou une icône,
 * `bg-[hsl(var(--marque-success)/0.12)]` pour un aplat de badge, ou la classe
 * `.marque-badge-success` quand c'est un badge complet.
 */
const PLAFOND_VERT_BRUT = 0;
const PLAFOND_ALPHA = 0;

describe("le vert des badges est celui de la charte", () => {
  it("aucune couleur verte brute de Tailwind hors components/ui", () => {
    const parFichier = fuites(VERT_BRUT);
    const total = [...parFichier.values()].reduce((n, v) => n + v.length, 0);
    if (total > PLAFOND_VERT_BRUT) {
      const detail = [...parFichier.entries()]
        .map(([f, v]) => `${f} (${v.join(", ")})`)
        .join(" ; ");
      throw new Error(
        `${total} couleurs vertes brutes de Tailwind pour un plafond de `
        + `${PLAFOND_VERT_BRUT}. La charte porte ce vert : `
        + `text-[hsl(var(--marque-success-texte))] pour un texte ou une icône, `
        + `bg-[hsl(var(--marque-success)/0.12)] pour un aplat, `
        + `.marque-badge-success pour un badge entier. Fautifs : ${detail}.`,
      );
    }
    expect(total).toBe(PLAFOND_VERT_BRUT);
  });

  it("l'alpha d'un jeton de charte se pose dans le hsl(), pas derrière", () => {
    const parFichier = fuites(ALPHA_HORS_HSL);
    const total = [...parFichier.values()].reduce((n, v) => n + v.length, 0);
    if (total > PLAFOND_ALPHA) {
      const detail = [...parFichier.entries()]
        .map(([f, v]) => `${f} (${v.join(", ")})`)
        .join(" ; ");
      throw new Error(
        `${total} aplats de charte à une opacité écrite hors du hsl(), pour un `
        + `plafond de ${PLAFOND_ALPHA}. Les classes .marque-badge-* posent `
        + `hsl(var(--jeton) / 0.12) : une écriture en /10 fabrique un style `
        + `de plus, invisible à la lecture et distincte à l'écran. `
        + `Fautifs : ${detail}.`,
      );
    }
    expect(total).toBe(PLAFOND_ALPHA);
  });

  /* LA GARDE DE LA GARDE. Les deux plafonds ci-dessus sont à zéro : un test
     à zéro qui cherche un motif FAUX est vert pour toujours, sans que rien
     ne le signale. Ici, le motif est éprouvé sur les chaînes exactes qui ont
     réellement été retirées du dépôt. */
  it("les deux motifs reconnaissent ce qui a été retiré", () => {
    expect(VERT_BRUT.test('className="h-3.5 w-3.5 text-emerald-600"')).toBe(true);
    expect(VERT_BRUT.test('classes = "bg-green-100 text-green-700"')).toBe(true);
    expect(VERT_BRUT.test('en_vie: "bg-emerald-500/10 border-emerald-200"')).toBe(true);
    expect(ALPHA_HORS_HSL.test('signe: "bg-[hsl(var(--marque-success))]/10"')).toBe(true);
    // Et ce qui est légitime ne rougit pas.
    expect(VERT_BRUT.test('className="text-marque-success"')).toBe(false);
    expect(VERT_BRUT.test('className="bg-[hsl(var(--marque-success)/0.12)]"')).toBe(false);
    expect(ALPHA_HORS_HSL.test('className="bg-[hsl(var(--marque-success)/0.12)]"')).toBe(false);
  });
});
