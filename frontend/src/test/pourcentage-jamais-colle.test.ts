/**
 * LE VERROU DU POURCENT DÉCOLLÉ.
 *
 * En français, le signe `%` se sépare de son chiffre par une espace INSÉCABLE.
 * `pourcentage()` et `pourcentageSigne()` la posent (U+00A0, écrite en
 * échappement dans `lib/formats.ts`), et c'est la règle du produit.
 *
 * CE QUE LE COLLAGE A COÛTÉ : des pourcentages collés à côté de pourcentages
 * corrects, sur le même écran (« 35% » à côté de « 1,20 % » dans un même
 * tableau, « 6 (60%) » en en-tête de l'onglet Leads).
 *
 * LA CAUSE, chaque fois, est la même et tient en trois caractères : `{x}%`
 * écrit à la main dans le JSX, au lieu de `{pourcentage(x, n)}`. Le rendu
 * paraît correct au premier coup d'oeil, ce qui est exactement pourquoi il
 * survit à la relecture.
 *
 * CE QUE LE VERROU VOIT : une expression JSX ou une interpolation de gabarit
 * suivie IMMÉDIATEMENT d'un `%`. C'est la forme qui a réellement existé ici.
 *
 * CE QU'IL NE VOIT PAS, et il faut le savoir :
 *
 * - un pourcentage écrit avec une espace ORDINAIRE (`{x} %`) : indiscernable
 *   à l'oeil de l'insécable, il ne se voit qu'au retour à la ligne ;
 * - un littéral figé dans une phrase (« moins de 1,5 % de frais ») ;
 * - `components/ui`, écarté : shadcn y écrit de vrais pourcentages CSS
 *   (`translateX(-${x}%)`, `width: 100%`), qui n'ont rien de typographique.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** Les fichiers de code de l'app : ni les tests, ni `components/ui`. */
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

/* `{expr}%` comme `${expr}%`. Le contenu est borné (pas d'accolade dedans, au
   plus 120 caractères) pour ne pas avaler un bloc entier sur une ligne
   compacte, et il doit porter autre chose qu'une chaîne : `{"100%"}` est une
   valeur CSS, pas un chiffre à formater. */
export const POURCENT_COLLE = /\$?\{[^{}"'`]{1,120}\}%/;

/* Un mot, une espace, un nombre collé à son « % », dans une même chaîne. */
const POURCENT_LITTERAL_COLLE = /["'`][^"'`]*[A-Za-zÀ-ÿ] \d+(,\d+)?%/;

/* Ce qui reste un pourcentage de MISE EN PAGE, jamais un chiffre lu : les
   dimensions et les décalages passés aux graphes et au style en ligne. Ils
   s'écrivent dans une chaîne, et c'est à ça qu'on les reconnaît. */
const CSS = /(style=|transform|width|height|Gap=|offset=|stopColor|translate|calc\()/;

const COMMENTAIRE = /^\s*(\/\/|\*|\/\*)/;

/**
 * LES DÉROGATIONS NOMMÉES : fichier, et nombre de pourcentages collés tolérés.
 * La liste est vide. Une dérogation ajoutée doit dire pourquoi, et le test
 * « aucune dérogation ne survit à ce qu'elle couvre » ci-dessous rougit tout
 * seul le jour où son motif tombe : la liste ne peut pas pourrir.
 */
const Derogations: Record<string, number> = {
};

function collesRestants(): { total: number; parFichier: Map<string, string[]> } {
  const parFichier = new Map<string, string[]>();
  let total = 0;
  for (const chemin of fichiersDuCode()) {
    const trouves: string[] = [];
    readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i) => {
      if (COMMENTAIRE.test(ligne) || CSS.test(ligne)) return;
      if (POURCENT_COLLE.test(ligne)) trouves.push(`l.${i + 1}`);
    });
    if (trouves.length > 0) {
      parFichier.set(chemin.slice(racineSrc.length + 1), trouves);
      total += trouves.length;
    }
  }
  return { total, parFichier };
}

/** Ce qui reste une fois les dérogations nommées retirées. Un fichier qui en
 *  porte PLUS que sa dérogation compte la différence : la dérogation couvre
 *  une ligne connue, pas le fichier. */
function horsDerogation(parFichier: Map<string, string[]>): Map<string, string[]> {
  const restant = new Map<string, string[]>();
  for (const [fichier, lignes] of parFichier) {
    const tolere = Derogations[fichier] ?? 0;
    if (lignes.length > tolere) restant.set(fichier, lignes.slice(tolere));
  }
  return restant;
}

/**
 * LE PLAFOND, ET IL NE SE RELÈVE PAS.
 *
 * **ZÉRO** pourcentage collé hors dérogation nommée : tous passent par
 * `pourcentage()`.
 */
const PLAFOND = 0;

describe("aucun pourcentage ne se colle à son chiffre", () => {
  it("le nombre de pourcentages collés ne remonte pas", () => {
    const restant = horsDerogation(collesRestants().parFichier);
    const total = [...restant.values()].reduce((n, l) => n + l.length, 0);
    if (total > PLAFOND) {
      const noms = [...restant.entries()]
        .map(([f, l]) => `${f} (${l.join(", ")})`)
        .join(" ; ");
      throw new Error(
        `${total} pourcentages collés à leur chiffre pour un plafond de `
        + `${PLAFOND}. Le français sépare le « % » de son nombre par une espace `
        + `insécable, et c'est pourcentage() / pourcentageSigne() qui la `
        + `posent (lib/formats.ts). À corriger : ${noms}.`,
      );
    }
    expect(total).toBeLessThanOrEqual(PLAFOND);
  });

  /* UNE DÉROGATION QUI NE COUVRE PLUS RIEN EST UNE DÉROGATION QUI MENT : elle
     laisserait rentrer un défaut neuf dans le fichier qu'elle nomme, sans que
     rien ne rougisse. Elle se retire le jour où son motif tombe. */
  it("aucune dérogation ne survit à ce qu'elle couvre", () => {
    const { parFichier } = collesRestants();
    for (const [fichier, tolere] of Object.entries(Derogations)) {
      expect({ fichier, colles: parFichier.get(fichier)?.length ?? 0 })
        .toEqual({ fichier, colles: tolere });
    }
  });

  /* GARDE-FOU DU GARDE-FOU : un plafond à zéro reste vert si le motif ne
     reconnaît plus rien. On lui repasse les trois formes exactes qui ont
     vécu dans ce dépôt, et deux qui ne doivent pas le déclencher. */
  it("le motif reconnaît bien ce qu'il a servi à retirer", () => {
    expect(POURCENT_COLLE.test("<CellulePoids>{ligne.poids}%</CellulePoids>"))
      .toBe(true);
    expect(POURCENT_COLLE.test("<p>{e.leads ? Math.round(x) : 0}%</p>"))
      .toBe(true);
    expect(POURCENT_COLLE.test("value={`${stats?.taux_rdv_pct ?? 0}%`}"))
      .toBe(true);
    // Ce qui est déjà formaté, et ce qui n'est pas un chiffre lu.
    expect(POURCENT_COLLE.test("<p>{pourcentage(k.value, 0)}</p>")).toBe(false);
    expect(POURCENT_COLLE.test('<BarChart barCategoryGap="36%" />')).toBe(false);
  });

  /* LE LITTÉRAL DANS UNE PHRASE : « Vision 100% business cabinet », écrit
     en dur dans un libellé. Le
     motif ci-dessus ne le voit pas : pas d'expression, un chiffre écrit en
     dur dans une chaîne. Il est reconnu ici à ce qui le distingue d'une
     valeur CSS (« 20% », `hsl(35 51% 64%)`) : un mot, une espace, puis le
     nombre collé à son « % », dans la même chaîne. */
  it("aucun pourcentage littéral ne se colle dans une phrase", () => {
    const trouves: string[] = [];
    for (const chemin of fichiersDuCode()) {
      readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i) => {
        if (COMMENTAIRE.test(ligne)) return;
        if (POURCENT_LITTERAL_COLLE.test(ligne)) trouves.push(`${chemin.slice(racineSrc.length + 1)} l.${i + 1}`);
      });
    }
    expect(trouves).toEqual([]);
  });

  it("le motif littéral reconnaît la phrase, pas la valeur CSS", () => {
    expect(POURCENT_LITTERAL_COLLE.test('permissions: ["Vision 100% business cabinet"]')).toBe(true);
    expect(POURCENT_LITTERAL_COLLE.test('"moins de 1,5% de frais"')).toBe(true);
    expect(POURCENT_LITTERAL_COLLE.test('"Vision 100\\u00a0% business cabinet"')).toBe(false);
    expect(POURCENT_LITTERAL_COLLE.test('largeur: nomme ? "20%" : "24%",')).toBe(false);
    expect(POURCENT_LITTERAL_COLLE.test("outline: 2px solid hsl(35 51% 44%);")).toBe(false);
  });

  it("le balayage lit bien l'app", () => {
    expect(fichiersDuCode().length).toBeGreaterThan(300);
  });
});
