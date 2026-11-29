/**
 * Les lignes de résumé des actifs, des crédits et des revenus sur UNE
 * grille, `components/crm/LigneResume.tsx`. Ce garde casse si un des trois
 * blocs reprend sa propre grille, ou si les colonnes communes divergent.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  CELLULE_MONTANT, CLASSES_LIGNE_RESUME, EnTeteLignesResume, STYLE_ENTETE, type VarianteLigne,
} from "@/components/crm/LigneResume";
import { LigneActif } from "@/components/crm/patrimoine/LigneActif";

const source = (chemin: string) => readFileSync(resolve(__dirname, "..", chemin), "utf-8");

const BLOCS: [string, VarianteLigne][] = [
  ["components/crm/patrimoine/LigneActif.tsx", "actifs"],
  ["components/crm/BlocCredits.tsx", "credits"],
  ["components/crm/BlocRevenus.tsx", "revenus"],
];

/** Le gabarit des colonnes en ligne, sans la requête de conteneur. */
const gabarit = (variante: VarianteLigne) =>
  /grid-cols-\[(minmax\(0,24rem\)[^\]]*)\]/.exec(CLASSES_LIGNE_RESUME[variante].grille)?.[1].split("_") ?? [];

describe("les trois blocs passent par la ligne de résumé partagée", () => {
  it.each(BLOCS)("%s : `LigneResume`, variante « %s », et pas de grille à lui", (chemin, variante) => {
    const code = source(chemin);
    expect(code).toContain('from "@/components/crm/LigneResume"');
    expect(code).toMatch(/<LigneResume\b/);
    expect(code).toContain(`variante="${variante}"`);
    // Une grille de colonnes écrite à la main dans le bloc : elle divergerait.
    // Seule exception : la légende des anneaux de revenus (pastille de
    // 0.5rem en tête), qui n'est pas une ligne de liste.
    expect(code.replace(/grid-cols-\[0\.5rem_[^\]]*\]/g, "")).not.toMatch(/grid-cols-\[/);
  });

  it.each(BLOCS.slice(1))("%s : l'en-tête de colonnes est celui de la ligne partagée", (chemin, variante) => {
    expect(source(chemin)).toMatch(new RegExp(`<EnTeteLignesResume variante="${variante}"`));
  });

  it("une ligne d'actif rendue porte la grille de la variante « actifs »", () => {
    render(<LigneActif id="l" nom="Livret A" titre="Livret A" montant="5 000 €" surOuvrir={() => {}} />);
    const grille = screen.getByTestId("ligne-actif").querySelector("[data-grille-ligne]");
    expect(grille?.className).toBe(CLASSES_LIGNE_RESUME.actifs.grille);
  });
});

describe("les colonnes communes s'alignent d'une variante à l'autre", () => {
  it("actifs et crédits, [ce qui se lit] puis les actions dans la colonne fixe de « Ajouter »", () => {
    for (const variante of ["actifs", "credits"] as const) {
      expect(CLASSES_LIGNE_RESUME[variante].grille, variante).toBe("grid grid-cols-[minmax(0,1fr)_6rem] items-center gap-x-4");
    }
  });

  it("revenus : nom au plus 24rem, montant 8rem juste après, régime, l'espace élastique, les actions", () => {
    expect(gabarit("revenus")).toEqual(["minmax(0,24rem)", "8rem", "12rem", "minmax(0,1fr)", "2rem"]);
  });

  it("chaque variante bascule en ligne au même seuil pour la grille, la zone, le nom et l'en-tête", () => {
    const seuils = (variante: VarianteLigne) => {
      const classes = CLASSES_LIGNE_RESUME[variante];
      return [...new Set(
        [classes.grille, classes.zone, classes.nom, classes.montant, classes.secondaire, classes.entete]
          .flatMap((c) => [...c.matchAll(/@container\(min-width:([\d.]+rem)\)/g)].map((m) => m[1])),
      )];
    };
    // Les actifs n'ont qu'une disposition au-dessus de 22rem : pas de seuil.
    expect(seuils("actifs")).toEqual([]);
    expect(seuils("credits")).toEqual(["36rem"]);
    expect(seuils("revenus")).toEqual(["39rem"]);
  });

  it("le même écart entre colonnes partout : il place le montant", () => {
    for (const variante of ["actifs", "credits", "revenus"] as const) {
      expect(CLASSES_LIGNE_RESUME[variante].grille.split(" "), variante).toContain("gap-x-4");
      expect(CLASSES_LIGNE_RESUME[variante].zone.split(" "), variante).toContain("gap-x-4");
    }
  });

  it("le montant : aligné à droite, chiffres tabulaires, d'un seul tenant, 16 px en gras", () => {
    for (const classe of ["text-right", "tabular-nums", "whitespace-nowrap", "font-semibold", "text-base"]) {
      expect(CELLULE_MONTANT.split(" ")).toContain(classe);
    }
    expect(CLASSES_LIGNE_RESUME.actifs.montant).toBe(CELLULE_MONTANT);
    expect(CLASSES_LIGNE_RESUME.credits.montant).toBe(CELLULE_MONTANT);
    // Les revenus gardent leur montant de 14 px.
    expect(CLASSES_LIGNE_RESUME.revenus.montant.split(" ")).toEqual(expect.arrayContaining(["text-sm", "font-semibold", "text-right"]));
  });
});

describe("les en-têtes de colonnes, un seul style", () => {
  it("12 px, casse de phrase, gris", () => {
    expect(STYLE_ENTETE.split(" ")).toEqual(expect.arrayContaining(["text-xs", "text-muted-foreground"]));
    expect(STYLE_ENTETE).not.toMatch(/uppercase|text-\[(0\.6875rem|1[01]px)\]/);
  });

  it("l'en-tête repose sur la grille de sa variante", () => {
    render(<EnTeteLignesResume variante="credits" montant="Restant dû" secondaire="Mensualités" testId="entete" />);
    const grille = screen.getByTestId("entete").querySelector("[data-grille-entete]");
    expect(grille?.className).toContain(CLASSES_LIGNE_RESUME.credits.grille);
    expect(grille?.className).toContain(STYLE_ENTETE);
  });

});

describe("une seule écriture des unités périodiques", () => {
  it("les montants mensuels des crédits s'écrivent « €/mois », sans espaces autour de la barre", () => {
    const code = source("components/crm/BlocCredits.tsx");
    expect(code).not.toMatch(/[}>`] \/ mois/);
  });
});
