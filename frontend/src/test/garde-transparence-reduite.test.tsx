/**
 * Verrou : sous « Réduire la transparence » (macOS, iOS), la surface pleine
 * des `marque-card` ne doit pas écraser le fond d'une carte colorée.
 *
 * Régression vue en prod : la règle
 * `@media (prefers-reduced-transparency: reduce)` d'`index.css` est hors de
 * tout `@layer`, donc APRÈS les utilities : `.marque-card { background: card }`
 * battait `bg-primary`. Une tuile colorée du tableau de bord devenait blanche,
 * son texte crème (`text-primary-foreground`) illisible. Toutes les cartes
 * colorées étaient touchées.
 *
 * Deux sources de surface pleine, deux verrous : la règle d'`index.css`
 * (cartes `marque-card` hors `Card`) et la variante `solide:bg-card` du
 * composant `Card`, que tailwind-merge garde à côté du `bg-primary` de l'écran.
 */
import { render } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { Card } from "@/components/ui/card";

const css = readFileSync(resolve(__dirname, "..", "index.css"), "utf8");

function blocTransparenceReduite(): string {
  const debut = css.indexOf("@media (prefers-reduced-transparency: reduce)");
  expect(debut).toBeGreaterThan(-1);
  let profondeur = 0;
  for (let i = css.indexOf("{", debut); i < css.length; i++) {
    if (css[i] === "{") profondeur++;
    if (css[i] === "}" && --profondeur === 0) return css.slice(debut, i + 1);
  }
  throw new Error("bloc @media non refermé");
}

describe("transparence réduite", () => {
  it("la surface pleine ne repeint pas une marque-card qui porte un bg-*", () => {
    const bloc = blocTransparenceReduite().replace(/\/\*[\s\S]*?\*\//g, "");
    const selecteurs = [...bloc.matchAll(/([^{}]+)\{/g)]
      .flatMap((m) => m[1].split(","))
      .map((s) => s.trim())
      .filter((s) => /\.marque-card\b/.test(s) && !s.startsWith("@"));
    expect(selecteurs.length).toBeGreaterThan(0);
    for (const s of selecteurs) {
      expect(s, `« ${s} » repeint aussi les cartes colorées`).toContain(':not([class*="bg-"])');
    }
  });

  it("une Card colorée par l'écran ne reçoit pas la surface pleine blanche", () => {
    const { container } = render(<Card className="marque-card bg-primary text-primary-foreground" />);
    const classes = (container.firstChild as HTMLElement).className.split(/\s+/);
    expect(classes).toContain("bg-primary");
    expect(classes).not.toContain("solide:bg-card");
  });

  it("une Card ordinaire garde la surface pleine", () => {
    const { container } = render(<Card className="marque-card" />);
    expect((container.firstChild as HTMLElement).className.split(/\s+/)).toContain("solide:bg-card");
  });
});
