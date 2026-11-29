/**
 * La police des chiffres : celle de la section immobilier, appliquée par
 * défaut partout, y compris dans le PDF généré. La section immobilier écrit ses montants en
 * `text-sm tabular-nums` : Inter, chiffres tabulaires. C'est donc la règle du
 * corps de page, saisie comprise ; le document généré la tient de son côté
 * (`backend/tests/test_rapport_bilan.py`, mesuré dans Chromium).
 *
 * jsdom ne calcule aucun style : ce test tient la feuille, pas le rendu. Ce
 * qu'il empêche, c'est qu'une retouche de `index.css` retire la règle sans
 * que rien ne rougisse.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(__dirname, "../index.css"), "utf-8");

describe("la police des chiffres, par défaut partout", () => {
  it("le corps de page est en chiffres tabulaires", () => {
    expect(css).toMatch(/body\s*\{\s*@apply[^;]*\btabular-nums\b[^;]*;/);
  });

  it("les champs de saisie héritent la variante numérique du corps", () => {
    // Le navigateur leur impose `font: -webkit-small-control`, qui remet la
    // variante à zéro : sans cette ligne, un montant tapé ne s'aligne pas
    // sur le montant affiché à côté.
    expect(css).toMatch(
      /input,\s*textarea,\s*select,\s*button\s*\{\s*font-variant-numeric:\s*inherit;/,
    );
  });

  it("la référence, la section immobilier de la fiche, écrit ses montants en tabulaire", () => {
    const fiche = readFileSync(resolve(__dirname, "../pages/FicheClient.tsx"), "utf-8");
    // La carte, pas la tuile de tête qui porte le même libellé.
    const immobilier = fiche.split("{/* Immobilier */}")[1]?.split("{/* LES QUATRE BLOCS FINANCIERS")[0] ?? "";
    // Borné par le marqueur qui ouvre les blocs financiers : sans lui, le test lisait toute la suite du fichier.
    expect(immobilier.length).toBeGreaterThan(0);
    // Les montants des biens sont ceux de la ligne de résumé, `LigneActif`.
    expect(immobilier).toContain("<LigneActif");
    // La ligne d'actif repose sur la ligne de résumé partagée.
    const ligne = readFileSync(resolve(__dirname, "../components/crm/LigneResume.tsx"), "utf-8");
    // 16 px, en gras.
    expect(ligne).toContain("text-base font-semibold tabular-nums");
  });
});
