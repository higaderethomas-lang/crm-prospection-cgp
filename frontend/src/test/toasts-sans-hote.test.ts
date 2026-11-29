/**
 * LE VERROU DES NOTIFICATIONS MUETTES.
 *
 * Aucun `<Toaster />` n'est monté dans l'app : plus aucune pop-up, ERREURS
 * COMPRISES. Un appel `toast` serait donc silencieux : un refus serveur -
 * 409, 422, 503 - disparaîtrait, et le bouton aurait l'air cassé. Exemples
 * de ce qui se perdrait :
 *
 * - un envoi qui répond 503 `google_non_configure` sans que rien ne
 *   s'affiche ;
 * - une validation qui rend la phrase exacte qui manque (409) dans un
 *   toast que personne ne voit ;
 * - un dépôt de document en conflit qui porterait sa confirmation DANS le
 *   toast : ce ne serait pas un message perdu, ce serait le seul chemin vers
 *   l'action.
 *
 * Le dépôt ne contient rien qui puisse produire un toast : ni les hôtes
 * `components/ui/toaster.tsx` et `sonner.tsx`, ni les helpers
 * `toastErreur` / `useToastErreur` de `lib/erreurs.ts`, ni la fabrique
 * shadcn `hooks/use-toast.ts` (`useToast`, `toast`).
 *
 * CE FICHIER NE RÉPARE RIEN, IL EMPÊCHE LA RECHUTE. Deux verrous :
 *
 * 1. aucun hôte de toast n'est remonté, ET aucun ne vit dans le dépôt ;
 * 2. le nombre d'appels ne remonte jamais, LES DEUX FAMILLES COMPRISES. La
 *    seconde échappe facilement au comptage : le toast shadcn
 *    ne s'écrit ni `toast.error(` ni `toastErreur(`, mais `useToast()` puis
 *    `toast({ title, description })`. `APPEL` nomme les deux.
 *
 * CE QUE LE VERROU NE VOIT TOUJOURS PAS : une bibliothèque de notification
 * TIERCE qu'on installerait demain (`react-hot-toast`, `notistack`), ou un
 * appel indirect (`const t = toast; t({...})`). Il garde les deux familles
 * connues, pas la notion de pop-up en général.
 *
 * LE REMÈDE, quand on en croise un : écrire le message à l'endroit du geste.
 * `components/commun/CompteRendu` pour ce qu'un geste vient de faire,
 * `components/commun/BandeauRefus` pour ce qui n'a pas pu être chargé.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** Les fichiers de code de l'app : ni les tests, ni les composants shadcn
 *  (`components/ui`, qui n'appellent aucun toast depuis que les deux hôtes
 *  en sont partis). */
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

/* Un APPEL, pas une mention : les commentaires de ce dépôt parlent beaucoup
   des toasts retirés, et les compter ferait rougir le verrou à chaque note
   ajoutée. Le `[^a-zA-Z.]` en tête écarte `useToastErreur` d'un `toastErreur`
   déjà compté, et le point écarte les propriétés d'un objet.

   LES DEUX FAMILLES :
   - la maison : `toast.error(`, `toastErreur(`, `useToastErreur(` ;
   - shadcn : `useToast()` pour prendre la fabrique, `toast({` pour l'appeler.
     `toast({` et non `toast(` : le second attraperait `setToast(x)` ou
     `montrerToast(y)`, et le toast shadcn prend TOUJOURS un objet littéral
     (`{ title, description, variant }`), jamais autre chose. */
const APPEL =
  /(^|[^a-zA-Z.])((toast\.(error|success|info|warning)|toastErreur|useToastErreur)\(|useToast\(\)|toast\(\{)/;
const COMMENTAIRE = /^\s*(\/\/|\*|\/\*)/;

function appelsRestants(): { total: number; parFichier: Map<string, number> } {
  const parFichier = new Map<string, number>();
  let total = 0;
  for (const chemin of fichiersDuCode()) {
    const lignes = readFileSync(chemin, "utf-8").split("\n");
    const n = lignes.filter((l) => APPEL.test(l) && !COMMENTAIRE.test(l)).length;
    if (n > 0) {
      parFichier.set(chemin.slice(racineSrc.length + 1), n);
      total += n;
    }
  }
  return { total, parFichier };
}

/**
 * LE PLAFOND, ET IL NE SE RELÈVE PAS : ZÉRO, pour les deux familles.
 *
 * Un test rouge ici veut donc dire qu'un toast vient d'être AJOUTÉ à une app
 * qui n'a aucun moyen de l'afficher. Écrire le message à l'endroit du geste
 * est la seule réponse ; monter le chiffre n'en est pas une.
 */
const PLAFOND = 0;

describe("aucune notification ne tombe dans le vide", () => {
  it("aucun hôte de toast n'est monté dans l'app", () => {
    const app = readFileSync(resolve(racineSrc, "App.tsx"), "utf-8");
    /* Les deux hôtes absents d'`App.tsx` : `<Toaster />` de
       shadcn et `<Sonner />`. */
    expect(app).not.toMatch(/<\s*Toaster/);
    expect(app).not.toMatch(/<\s*Sonner/);
  });

  /* LE VERROU : les hôtes ne vivent plus dans le dépôt, et ce qui se garde,
     c'est qu'ils ne REVIENNENT pas.

     CHEMINS COMPLETS, ET C'EST LE POINT : `use-toast.ts` vit dans `hooks/`,
     pas dans `components/ui/`. Un chemin faux dans un `existsSync` négatif
     est toujours vert : il faut lire le chemin, pas seulement le nom. */
  it("aucun hôte de toast n'existe dans le dépôt", () => {
    const hotes = [
      ["components", "ui", "toaster.tsx"],
      ["components", "ui", "sonner.tsx"],
      /* La fabrique, et le ré-export de deux lignes qui la republiait sous
         `components/ui` : les deux chemins ont existé, les deux se gardent. */
      ["hooks", "use-toast.ts"],
      ["components", "ui", "use-toast.ts"],
      /* Les primitives shadcn (`Toast`, `ToastViewport`, `ToastTitle`...),
         dernier maillon de la chaîne : elles n'étaient importées que par
         `toaster.tsx` et par la fabrique. Listées ici parce que les reposer
         suffirait à remonter un hôte en trois lignes. */
      ["components", "ui", "toast.tsx"],
    ];
    for (const hote of hotes) {
      const chemin = join(racineSrc, ...hote);
      expect({ hote: hote.join("/"), existe: existsSync(chemin) })
        .toEqual({ hote: hote.join("/"), existe: false });
    }
  });

  it("le nombre d'appels de toast ne remonte pas", () => {
    const { total, parFichier } = appelsRestants();
    if (total > PLAFOND) {
      const pires = [...parFichier.entries()]
        .sort((a, b) => b[1] - a[1])
        .slice(0, 5)
        .map(([f, n]) => `${f} (${n})`)
        .join(", ");
      throw new Error(
        `${total} appels de toast pour un plafond de ${PLAFOND}. Aucun hôte `
        + `n'est monté depuis le 2026-09-01 : ce qu'ils annoncent tombe dans `
        + `le vide. Écrivez le message à l'endroit du geste (CompteRendu, `
        + `BandeauRefus). Les plus chargés : ${pires}.`,
      );
    }
    expect(total).toBeLessThanOrEqual(PLAFOND);
  });

});
