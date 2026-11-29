/**
 * LE MÊME GESTE, LE MÊME MOT ET LA MÊME COULEUR.
 *
 * Mesuré un jour : 21 boutons d'action principale dorés (cabinet,
 * utilisateur, périmètre, lead, rendez-vous, relance, import) contre 97 au
 * vert de la variante `default`. La règle : une action principale a une
 * seule couleur dans le produit (`primary` partout, l'accent reste aux
 * marqueurs) ; rien ne la gardait, et
 * l'or était revenu par copie d'une modale à l'autre.
 *
 * Même chose pour le verbe : « Ajouter » en création, « Enregistrer » en
 * édition (convention du pied de modale). L'administration
 * disait encore « Créer » pour le cabinet, l'utilisateur et le périmètre.
 *
 * `components/ui/` est hors périmètre : c'est shadcn livré.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

function fichiersDuCode(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (["test", "ui"].includes(entree.name)) continue;
      trouves.push(...fichiersDuCode(chemin));
    } else if (entree.name.endsWith(".tsx")) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

/** Les balises ouvrantes `<Button ...>` d'un fichier. Une flèche `=>` dans
 *  un attribut n'arrête pas la balise : on avance accolade par accolade. */
function balisesButton(texte: string): string[] {
  const balises: string[] = [];
  let i = texte.indexOf("<Button");
  while (i !== -1) {
    let profondeur = 0;
    let j = i + 7;
    for (; j < texte.length; j++) {
      const c = texte[j];
      if (c === "{") profondeur++;
      else if (c === "}") profondeur--;
      else if (c === ">" && profondeur === 0) break;
    }
    balises.push(texte.slice(i, j + 1));
    i = texte.indexOf("<Button", j);
  }
  return balises;
}

describe("action principale : une seule couleur", () => {
  it("aucun bouton n'est doré à la main (bg-accent plein)", () => {
    const fautifs: string[] = [];
    for (const chemin of fichiersDuCode()) {
      for (const balise of balisesButton(readFileSync(chemin, "utf8"))) {
        if (/(?<![\w:/-])bg-accent(?![\w/-])/.test(balise)) {
          fautifs.push(`${chemin.replace(racineSrc, "src")} : ${balise.slice(0, 80)}`);
        }
      }
    }
    expect(fautifs).toEqual([]);
  });
});

