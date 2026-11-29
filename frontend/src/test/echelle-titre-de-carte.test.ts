/**
 * UNE SEULE ÉCHELLE POUR LE TITRE DE CARTE.
 *
 * LE RELEVÉ (au navigateur et sur la source). Le produit comptait
 * 126 `<CardTitle>` et TROIS façons de les habiller, mesurées en classe
 * effective :
 *
 *   A  16 px / 600 / Inter   `typo-card-title`              43 emplois
 *   B  14 px / 500 / Inter   `text-sm font-medium`          42 emplois
 *   C  16 px / 700 / Inter   `text-base font-sans font-bold` 19 emplois
 *   D  16 px / 600 / Inter   aucune classe de taille        21 emplois
 *      (le défaut de `components/ui/card.tsx`, qui EST l'échelle)
 *
 * B et C viennent du gabarit d'origine du front, qui portait déjà deux
 * conventions. A est l'échelle que le produit s'est ensuite donnée
 * (`index.css`, « 16 px titre de bloc `.typo-card-title` (= défaut
 * CardTitle) »).
 *
 * CE QUE LES TROIS FORMES DISTINGUENT : RIEN. C'est le point, et il se
 * mesure. Les 126 `<CardTitle>` du produit sont TOUS à une profondeur
 * d'imbrication `<Card>` de 1 : il n'existe nulle part de carte dans une
 * carte, donc pas de titre de second niveau à distinguer d'un titre de
 * premier niveau. Mieux : les trois formes cohabitent dans le MÊME écran, en
 * cartes soeurs. Sur la fiche client, `BlocCredits` (B) et
 * `ParcoursCommercialSection` (A) sont deux enfants directs de la même pile,
 * au même balisage (`<Card className="marque-card"><CardHeader><CardTitle>`),
 * et se lisent à deux tailles. La forme ne portait donc aucune information.
 *
 * L'HYPOTHÈSE ÉCARTÉE, parce qu'elle était la bonne question : `text-sm
 * font-medium` est la tuile de KPI de shadcn (petit libellé, chiffre héro en
 * dessous), et là ce serait une seconde forme légitime. Compté : 1 emploi sur
 * 42 a un gros chiffre sous son titre, et c'est
 * `PlafondEpargneRetraiteCard`, une carte de section ordinaire à icône. Les
 * vraies tuiles de KPI du produit ne passent pas par `CardTitle` : elles ont
 * leur propre couple `typo-kpi-label` / `typo-kpi-hero`.
 *
 * POURQUOI L'ÉCHELLE GAGNE, ET NON LA MAJORITÉ. À 14 px / 500, un titre de
 * carte tombe sous le contenu qu'il coiffe : mesuré sur la fiche client, le
 * titre « Rendez-vous » se rendait plus faible que « Revue de prévoyance »
 * imprimé DANS sa propre carte. Un titre qui ne domine pas son bloc n'est
 * plus un titre. À 16 px / 600, la pile reste lisible de haut en bas : titre
 * de page 24 px > titre de bloc 16 px > corps 14 px.
 *
 * LA RÈGLE QUE CE VERROU TIENT : sur un `<CardTitle>`, aucune utility brute
 * de TAILLE (`text-sm`, `text-base`, `text-lg`…) ni de GRAISSE
 * (`font-medium`, `font-bold`…). La taille vient de l'échelle, soit par le
 * défaut du composant, soit nommée `typo-card-title`. Les classes de mise en
 * page (`flex`, `gap-2`, `truncate`) et de couleur restent libres.
 *
 * ATTENTION EN LISANT LA CLASSE : `typo-card-title` vit dans `@layer
 * components` et PERD contre une utility posée sur le même élément. La classe
 * effective mesurée au navigateur est bien `text-base font-semibold` (les
 * utilities du défaut de `card.tsx`), `typo-card-title` n'y ajoute que la
 * couleur. C'est pourquoi ce verrou interdit l'utility de taille au lieu
 * d'exiger la classe nommée : c'est l'utility qui décide du rendu.
 *
 * `components/ui/` est hors périmètre : c'est shadcn tel quel, et c'est lui
 * qui porte le défaut de l'échelle.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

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
    } else if (entree.name.endsWith(".tsx")) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

/* L'ouverture de la balise, attributs compris. `[\s\S]` et non `.` : un
   `<CardTitle>` s'écrit couramment sur trois lignes. */
const OUVERTURE_CARD_TITLE = /<CardTitle\b([\s\S]*?)>/g;

/* `className="..."` comme `className={...}` : les deux se rencontrent, et un
   gabarit peut poser la taille dans une expression. */
const CLASSE = /className=(?:"([^"]*)"|\{([^}]*)\})/;

/** `text-sm`, `text-base`, `text-[10px]`… mais pas `text-foreground`. */
const TAILLE_BRUTE = /\btext-(?:xs|sm|base|lg|\d?xl|\[[^\]]+\])\b/;

/** `font-medium`, `font-bold`… mais pas `font-sans` ni `font-display`. */
const GRAISSE_BRUTE = /\bfont-(?:thin|extralight|light|normal|medium|semibold|bold|extrabold|black)\b/;

interface Emploi {
  fichier: string;
  ligne: number;
  classe: string;
}

function emploisDeCardTitle(): Emploi[] {
  const emplois: Emploi[] = [];
  for (const chemin of fichiersDuCode()) {
    const source = readFileSync(chemin, "utf8");
    for (const trouve of source.matchAll(OUVERTURE_CARD_TITLE)) {
      const attributs = trouve[1] ?? "";
      const classe = CLASSE.exec(attributs);
      emplois.push({
        fichier: relative(racineSrc, chemin),
        ligne: source.slice(0, trouve.index).split("\n").length,
        classe: classe ? (classe[1] ?? classe[2] ?? "") : "",
      });
    }
  }
  return emplois;
}

describe("échelle typographique du titre de carte", () => {
  it("aucun titre de carte ne pose sa propre taille", () => {
    const emplois = emploisDeCardTitle();
    // Le verrou ne vaut que s'il a de quoi mordre : un jour où plus rien ne
    // s'appelle `CardTitle`, il passerait vert sans rien avoir lu.
    expect(emplois.length).toBeGreaterThan(30);

    const hors = emplois.filter((e) => TAILLE_BRUTE.test(e.classe));
    expect(
      hors.map((e) => `${e.fichier}:${e.ligne} → "${e.classe}"`),
      "un titre de carte prend la taille de l'échelle (16 px), pas la sienne",
    ).toEqual([]);
  });

  it("aucun titre de carte ne pose sa propre graisse", () => {
    const hors = emploisDeCardTitle().filter((e) => GRAISSE_BRUTE.test(e.classe));
    expect(
      hors.map((e) => `${e.fichier}:${e.ligne} → "${e.classe}"`),
      "un titre de carte est semi-gras par l'échelle ; ni medium ni bold à la main",
    ).toEqual([]);
  });
});
