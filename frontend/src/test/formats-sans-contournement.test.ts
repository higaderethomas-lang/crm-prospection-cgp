/**
 * LE VERROU DES FORMATS D'AFFICHAGE.
 *
 * `lib/formats.ts` est le point de vérité unique de tout ce qui s'écrit en
 * chiffres : dates, montants, pourcentages, nombres. Chacun de ses formateurs
 * porte sa raison en docstring, et c'est ce qui fait qu'une même donnée s'écrit
 * pareil d'un écran à l'autre.
 *
 * CE QUE LE CONTOURNEMENT COÛTE :
 *
 * - **plusieurs formats de date** : un site qui pose son propre
 *   `new Date(x).toLocaleDateString("fr-FR")`, ou redéfinit localement un
 *   `dateCourte` qui masque celui de `formats.ts`, finit par écrire
 *   « Signée le 03 sept. 2026 » au-dessus de « Envoyée le 03/09/2026 » sur
 *   une même carte.
 * - **des montants en `toLocaleString("fr-FR") + " €"`**, c'est-à-dire
 *   avec une espace ORDINAIRE (U+0020) devant le symbole là où `euros()` pose
 *   l'insécable d'`Intl`. Invisible en ligne, visible au retour à la ligne :
 *   le « € » part seul.
 * - **des `Intl.NumberFormat` privés** qui recréent `euros()` à l'identique
 *   ou aux centimes. Les centimes ont une VRAIE raison : ils vivent dans
 *   `formats.ts` sous le nom `eurosAvecCentimes`, avec elle.
 *
 * CE VERROU NE RÉPARE RIEN, IL EMPÊCHE LA RECHUTE. Un rouge ici veut dire
 * qu'un écran vient de refabriquer un format au lieu d'appeler celui du
 * produit. La réponse n'est jamais de monter le plafond : ou bien le
 * formateur existe (`dateCourte`, `dateMoyenne`, `euros`, `pourcentage`,
 * `moisEtAnnee`, `dateAxeGraphe`...), ou bien il manque et s'écrit dans
 * `formats.ts` AVEC SA RAISON, comme les vingt-deux qui y sont.
 *
 * CE QUE LE VERROU NE VOIT PAS. Un `toLocaleString("fr-FR")` NU sur un
 * COMPTE (« 2 929 contacts », « 31 lignes retenues ») n'est pas un montant et
 * reste permis : il n'y a pas de formateur d'entier groupé, et il n'y a pas
 * de convention à trahir. Ne sont donc comptés que les trois gestes qui
 * DOUBLENT un formateur existant.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** Les fichiers de code de l'app : ni les tests, ni `components/ui` (shadcn
 *  livré), ni `lib/formats.ts` lui-même, qui est l'endroit où ces appels DOIVENT vivre. */
function fichiersDuCode(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (entree.name === "test" || entree.name === "ui") continue;
      trouves.push(...fichiersDuCode(chemin));
    } else if (/\.tsx?$/.test(entree.name)) {
      if (chemin === join(racineSrc, "lib", "formats.ts")) continue;
      trouves.push(chemin);
    }
  }
  return trouves;
}

/**
 * Les trois contournements, et pourquoi ceux-là.
 *
 * - `toLocaleDateString` : toute date d'affichage passe par `formats.ts`, sans
 *   exception. C'est le seul motif qui n'a besoin d'aucune nuance.
 * - `toLocaleString` **sur la même ligne qu'un `€`** : le montant. Le compte
 *   nu reste libre (voir l'en-tête).
 * - `Intl.NumberFormat` et `Intl.DateTimeFormat` : la fabrique elle-même. Un
 *   formateur privé est un formateur qui dérive.
 */
const CONTOURNEMENTS: { nom: string; detecte: (ligne: string) => boolean }[] = [
  {
    nom: "toLocaleDateString",
    detecte: (l) => l.includes("toLocaleDateString"),
  },
  {
    nom: "toLocaleString avec un €",
    detecte: (l) => l.includes("toLocaleString") && l.includes("€"),
  },
  {
    nom: "Intl.NumberFormat / Intl.DateTimeFormat",
    detecte: (l) => /Intl\.(NumberFormat|DateTimeFormat)/.test(l),
  },
];

/* Une ligne de COMMENTAIRE ne contourne rien : ce dépôt documente beaucoup ce
   qu'il a retiré, et les compter ferait rougir le verrou à chaque note. Même
   convention que `toasts-sans-hote.test.ts`. */
const COMMENTAIRE = /^\s*(\/\/|\*|\/\*)/;

/**
 * LES DÉROGATIONS, NOMMÉES. Aucune aujourd'hui. Une dérogation se nomme ici
 * (fichier et nombre de lignes tolérées), avec sa raison et sa sortie
 * prévue ; le test « aucune dérogation ne survit à ce qu'elle couvre »
 * ci-dessous rougit tout seul le jour où elle n'a plus d'objet.
 */
const Derogations: Record<string, number> = {};

function contournementsRestants(): {
  total: number;
  parFichier: Map<string, string[]>;
} {
  const parFichier = new Map<string, string[]>();
  let total = 0;
  for (const chemin of fichiersDuCode()) {
    const trouves: string[] = [];
    readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i) => {
      if (COMMENTAIRE.test(ligne)) return;
      for (const { nom, detecte } of CONTOURNEMENTS) {
        if (detecte(ligne)) trouves.push(`l.${i + 1} ${nom}`);
      }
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
 *  des lignes connues, pas le fichier entier. */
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
 * ZÉRO contournement hors dérogation nommée. Chacun va sur le formateur de
 * sa surface : `dateCourte` dans un tableau, `dateMoyenne` dans une carte ou
 * une phrase, `moisEtAnnee` pour une échéance, `dateAxeGraphe` et
 * `dateAxeSemaine` pour les graduations d'Analytics, `euros` et
 * `eurosAvecCentimes` pour les montants.
 */
const PLAFOND = 0;

describe("aucun format ne se refabrique hors de lib/formats.ts", () => {
  it("le nombre de contournements ne remonte pas", () => {
    const restant = horsDerogation(contournementsRestants().parFichier);
    const total = [...restant.values()].reduce((n, l) => n + l.length, 0);
    if (total > PLAFOND) {
      const noms = [...restant.entries()]
        .map(([f, l]) => `${f} (${l.join(", ")})`)
        .join(" ; ");
      throw new Error(
        `${total} formats refabriqués pour un plafond de ${PLAFOND}. Une date, `
        + `un montant et un pourcentage n'ont qu'une définition, dans `
        + `lib/formats.ts, et chacune porte sa raison. Appelez le formateur de `
        + `la surface (dateCourte en tableau, dateMoyenne en carte, euros, `
        + `pourcentage) ; s'il manque, écrivez-le là-bas avec sa docstring. `
        + `À corriger : ${noms}.`,
      );
    }
    expect(total).toBeLessThanOrEqual(PLAFOND);
  });

  /* UNE DÉROGATION QUI NE COUVRE PLUS RIEN EST UNE DÉROGATION QUI MENT : elle
     laisserait rentrer un défaut neuf dans le fichier qu'elle nomme, sans que
     rien ne rougisse. Elle se retire le jour où son motif tombe. */
  it("aucune dérogation ne survit à ce qu'elle couvre", () => {
    const { parFichier } = contournementsRestants();
    for (const [fichier, tolere] of Object.entries(Derogations)) {
      expect({ fichier, contournements: parFichier.get(fichier)?.length ?? 0 })
        .toEqual({ fichier, contournements: tolere });
    }
  });

  /* GARDE-FOU DU GARDE-FOU. Un plafond à zéro reste vert si le balayage ne
     lit plus rien : un `continue` de trop dans `fichiersDuCode`, un dossier
     renommé, et le verrou passe à vide sans que personne ne le voie. On
     vérifie donc qu'il voit toujours l'app, et qu'il voit toujours
     `formats.ts` comme le SEUL endroit où ces appels vivent. */
  it("le balayage lit bien l'app, et épargne bien formats.ts", () => {
    const fichiers = fichiersDuCode();
    expect(fichiers.length).toBeGreaterThan(300);
    expect(fichiers).not.toContain(join(racineSrc, "lib", "formats.ts"));

    const formats = readFileSync(resolve(racineSrc, "lib", "formats.ts"), "utf-8");
    expect(formats).toContain("toLocaleDateString");
    expect(formats).toContain("Intl.NumberFormat");
  });
});
