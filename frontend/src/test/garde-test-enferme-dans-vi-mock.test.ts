/**
 * AUCUN TEST N'EST ECRIT A L'INTERIEUR D'UNE FABRIQUE `vi.mock(...)`.
 *
 * LE DEFAUT : un `it(...)` écrit dans la fabrique de
 * `vi.mock("@/lib/api", ...)`, **après son `return`**. La fabrique rend son
 * objet et n'atteint jamais la suite : le test ne tourne jamais.
 *
 * CE QUE ÇA COÛTE, et pourquoi cette garde existe : le dépôt croit couvrir
 * une règle qu'il ne couvre pas, aussi longtemps que personne ne relit.
 *
 * **RIEN DANS LA CHAÎNE D'OUTILS NE LE VOIT**, et c'est le seul motif de cette
 * garde :
 * - `tsc` ne voit rien : le code est syntaxiquement valide, simplement
 *   inatteignable ;
 * - `eslint` ne voit rien : `no-unreachable` s'arrête aux instructions d'une
 *   fonction, pas aux appels après un `return` dans une fabrique ;
 * - le compteur de tests ne voit rien : il ne sait pas combien il DEVRAIT y en
 *   avoir. Un test qui disparaît fait baisser un total que personne ne lit.
 *
 * Un test vert n'est donc pas une preuve : il faut vérifier qu'il EXISTE aux
 * yeux du lanceur. C'est ce que fait ce fichier.
 *
 * Vérifiée en cassant : sur une fabrique qui porte un test, elle nomme le
 * fichier et la ligne ; sur l'arbre sain, elle est verte.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

function fichiersDuCode(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) trouves.push(...fichiersDuCode(chemin));
    else if (/\.tsx?$/.test(entree.name)) trouves.push(chemin);
  }
  return trouves;
}

/**
 * L'indice du caractère qui ferme le bloc ouvert en `depart`.
 *
 * Comptage d'accolades ET de parenthèses, chaînes et commentaires sautés : une
 * accolade dans un littéral de gabarit ou dans une note fausserait le compte,
 * et ce dépôt commente beaucoup. Rend -1 si le bloc n'est pas fermé.
 */
function finDuBloc(source: string, depart: number): number {
  let profondeur = 0;
  let dansChaine: string | null = null;
  let dansLigne = false;
  let dansBloc = false;
  for (let i = depart; i < source.length; i++) {
    const c = source[i];
    const suivant = source[i + 1];
    if (dansLigne) {
      if (c === "\n") dansLigne = false;
      continue;
    }
    if (dansBloc) {
      if (c === "*" && suivant === "/") { dansBloc = false; i++; }
      continue;
    }
    if (dansChaine) {
      if (c === "\\") { i++; continue; }
      if (c === dansChaine) dansChaine = null;
      continue;
    }
    if (c === "/" && suivant === "/") { dansLigne = true; i++; continue; }
    if (c === "/" && suivant === "*") { dansBloc = true; i++; continue; }
    if (c === '"' || c === "'" || c === "`") { dansChaine = c; continue; }
    if (c === "(" || c === "{") profondeur++;
    else if (c === ")" || c === "}") {
      profondeur--;
      if (profondeur === 0) return i;
    }
  }
  return -1;
}

/* Le point et le tiret bas en tête écartent `monObjet.it(` et `unit(` ; les
   suffixes couvrent `it.each`, `it.skip`, `test.only`. */
const DECLARE = /(^|[^a-zA-Z.$_])(it|test)(\.(only|skip|todo|each|concurrent))?\s*\(/;

function testsEnfermes(): { fabriques: number; trouves: string[] } {
  const trouves: string[] = [];
  let fabriques = 0;
  for (const chemin of fichiersDuCode()) {
    const source = readFileSync(chemin, "utf-8");
    const motif = /vi\.mock\s*\(/g;
    let m: RegExpExecArray | null;
    while ((m = motif.exec(source)) !== null) {
      const ouvrante = m.index + m[0].length - 1;
      const fin = finDuBloc(source, ouvrante);
      if (fin === -1) continue;
      fabriques++;
      const corps = source.slice(ouvrante, fin);
      if (!DECLARE.test(corps)) continue;
      const ligne = source.slice(0, ouvrante).split("\n").length;
      trouves.push(`${chemin.slice(racineSrc.length + 1)} (fabrique ouverte l.${ligne})`);
    }
  }
  return { fabriques, trouves };
}

describe("un test déclaré est un test qui tourne", () => {
  it("aucun `it` ni `test` n'est enfermé dans une fabrique vi.mock", () => {
    const { fabriques, trouves } = testsEnfermes();
    // La garde ne vaut que si elle a réellement quelque chose à lire : un
    // balayage qui ne trouverait plus aucune fabrique serait vert pour la
    // mauvaise raison (chemin faux, arborescence déplacée).
    expect(fabriques).toBeGreaterThan(100);
    if (trouves.length > 0) {
      throw new Error(
        `${trouves.length} test(s) écrit(s) dans une fabrique vi.mock, donc `
        + `jamais exécuté(s) : ${trouves.join(", ")}. Sortez-les de la `
        + `fabrique et remettez-les dans leur describe.`,
      );
    }
    expect(trouves).toEqual([]);
  });
});
