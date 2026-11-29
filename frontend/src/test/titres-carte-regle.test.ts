/** Gardes de design sur des écarts systématiques. */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racine = resolve(__dirname, "..");

function fichiers(dossier = racine): string[] {
  const out: string[] = [];
  for (const e of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, e.name);
    if (e.isDirectory()) {
      if (e.name === "test" || e.name === "ui") continue;
      out.push(...fichiers(chemin));
    } else if (e.name.endsWith(".tsx")) out.push(chemin);
  }
  return out;
}

describe("titres de carte à la règle (icône h-4 or)", () => {
  it("aucune icône de titre de carte en h-5 vert ou en gris", () => {
    const fautifs = fichiers().flatMap((c) =>
      [...readFileSync(c, "utf8").matchAll(/<CardTitle className="typo-card-title flex items-center gap-2">\s*<(\w+) className="([^"]*)"/g)]
        .map((m) => [m[0], m[2], m[1]] as const)
        /* « Poche allocation » de l'atelier : le vert est la clé de couleur de
           la barre de répartition, pas un titre. */
        .filter((m) => !(c.endsWith("AllocationWizard.tsx") && m[2] === "PieChart"))
        .filter((m) => /h-5 w-5|text-primary|text-muted-foreground/.test(m[1]))
        .map((m) => `${relative(racine, c)} : ${m[1]}`),
    );
    expect(fautifs).toEqual([]);
  });

  it("l'or de charte n'écrit pas de texte (2,0:1), c'est --marque-gold-texte", () => {
    /* components/suivi : l'or y est posé sur la tuile vert foncé (contraste voulu). */
    const fautifs = fichiers().filter((c) => !c.includes("/suivi/")).flatMap((c) =>
      readFileSync(c, "utf8")
        .split("\n")
        .map((l, i) => [i + 1, l] as const)
        .filter(([, l]) => /<(p|span)\b[^>]*className="[^"]*text-\[hsl\(var\(--marque-gold\)\)\]/.test(l))
        .map(([i]) => `${relative(racine, c)}:${i}`),
    );
    expect(fautifs).toEqual([]);
  });

  it("aucun titre de carte en text-sm font-medium (la règle est typo-card-title)", () => {
    /* AtelierBilan : intertitre d'un bloc DANS la carte « Atelier » (séparé
       d'un border-t), sous son titre de carte ; 16 px le ferait concurrencer. */
    const fautifs = fichiers().filter((c) => !c.endsWith("AtelierBilan.tsx")).flatMap((c) =>
      [...readFileSync(c, "utf8").matchAll(/<h3 className="text-sm font-medium[^"]*">/g)].map(() => relative(racine, c)),
    );
    expect(fautifs).toEqual([]);
  });

  it("(tranches) : le taux et le montant de chaque marche tiennent sur une ligne", () => {
    /* L'escalier remplace la grille des tranches. */
    const texte = readFileSync(join(racine, "components/crm/EscalierBareme.tsx"), "utf8");
    expect(texte.match(/whitespace-nowrap text-center text-xs/g)?.length).toBe(2);
  });

  it("états vides de tableau en text-sm, sans italique, avec point final", () => {
    const fautifs = fichiers().flatMap((c) =>
      readFileSync(c, "utf8").split("\n").map((l, i) => [i + 1, l] as const)
        .filter(([, l]) => /italic[^>]*>\s*Aucun/.test(l))
        .map(([i]) => `${relative(racine, c)}:${i} italique`),
    );
    for (const f of ["pages/CRM.tsx"]) {
      const texte = readFileSync(join(racine, f), "utf8");
      for (const m of texte.matchAll(/(?:>|\? |: )"?(Aucune? [^<{}"]*?)"?(?=<|\}|\s*:)/g)) {
        if (!m[1].endsWith(".")) fautifs.push(`${f} : « ${m[1]} »`);
      }
    }
    expect(fautifs).toEqual([]);
  });

  it("pas de « PP /mois » (espace d'un seul côté de la barre)", () => {
    const fautifs = fichiers().filter((c) => /PP \/(mois|an)\b/.test(readFileSync(c, "utf8"))).map((c) => relative(racine, c));
    expect(fautifs).toEqual([]);
  });

  it("le squelette de la fiche personne n'a pas de tuiles (la fiche chargée n'en a pas)", () => {
    expect(readFileSync(join(racine, "pages/FicheClient.tsx"), "utf8")).toContain("<SqueletteFiche tuiles={false} />");
  });

});

