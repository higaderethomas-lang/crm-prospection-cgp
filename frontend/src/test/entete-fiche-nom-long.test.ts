/**
 * Un nom long était broyé.
 * À 1280 px, « Mireille SAUVAGE et Joris GUILLOT » tenait en 115 px sur cinq
 * lignes, coupé « GREENBL / ATT » : le titre était `flex-1 lg:basis-0`, donc
 * de base nulle, et le bloc d'actions (581 px, rétréci jamais) prenait toute
 * la place avant lui.
 *
 * Le titre a la priorité : sa base est sa largeur naturelle (`basis-auto`).
 * S'il ne tient pas à côté des actions, ce sont les ACTIONS qui passent à la
 * ligne (calées à droite, `ml-auto`), et le titre garde toute la rangée ; il
 * ne se replie qu'aux espaces. Mêmes classes sur la fiche personne et la
 * fiche société, depuis un seul endroit (`lib/entete-fiche`).
 *
 * jsdom ne mesure pas : la garde porte sur les classes qui font la mise en page.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { ACTIONS_ENTETE_FICHE, TITRE_ENTETE_FICHE } from "@/lib/entete-fiche";

const classes = (c: string) => c.split(/\s+/).filter(Boolean);

describe("l'en-tête de fiche donne la priorité au nom", () => {
  it("le bloc du titre prend sa largeur naturelle, jamais une base nulle", () => {
    const t = classes(TITRE_ENTETE_FICHE);
    expect(t).toContain("lg:basis-auto");
    expect(t).not.toContain("lg:basis-0");
    expect(t).not.toContain("flex-1");
    // Il grandit pour remplir sa rangée et peut céder sous un nom insécable.
    expect(t).toContain("flex-auto");
    expect(t).toContain("min-w-0");
    // Sous `lg`, le nom a toujours sa ligne.
    expect(t).toContain("basis-full");
  });

  it("les actions passent à la ligne, calées à droite, sans écraser le titre", () => {
    const a = classes(ACTIONS_ENTETE_FICHE);
    expect(a).toContain("ml-auto");
    expect(a).toContain("justify-end");
  });

  it.each(["FicheClient", "FicheSociete"])("la page %s pose ces deux classes et ne coupe jamais un nom n'importe où", (page) => {
    const source = readFileSync(resolve(__dirname, `../pages/${page}.tsx`), "utf-8");
    const entete = source.slice(source.indexOf("<header className={BANDEAU_FICHE}>")).slice(0, 6000);
    expect(entete).toContain("className={TITRE_ENTETE_FICHE}");
    expect(entete).toContain("className={ACTIONS_ENTETE_FICHE}");
    expect(entete).not.toMatch(/break-all|\[overflow-wrap:anywhere\]|\[word-break:break-all\]/);
    // Le titre ne coupe qu'un mot plus large que la rangée (nom insécable).
    expect(entete).toMatch(/<h1 className="typo-page-title[^"]*\bmin-w-0\b[^"]*\bbreak-words\b/);
  });
});
