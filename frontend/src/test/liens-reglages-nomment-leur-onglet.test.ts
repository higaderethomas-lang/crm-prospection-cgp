/**
 * Régression : un lien vers /reglages sans onglet ouvre le mauvais onglet
 * depuis que la page est en onglets.
 *
 * CE QUI S'EST PASSÉ. Les Réglages sont passés en trois onglets (Compte,
 * Mails, Cabinet). Radix ne monte PAS le contenu d'un
 * onglet inactif : la page ouverte sans `?section=` s'ouvre sur Compte, et
 * rien de l'onglet Mails n'est dans le DOM. Or les cinq liens que le CRM pose
 * vers les Réglages visent tous l'onglet Mails :
 *
 *   - « Modifier mes modèles », dans la modale de préparation du mail ;
 *   - « la signature de vos Réglages », sous le champ `{signature}` (retiré
 *     depuis avec la ligne grise qui le portait) ;
 *   - trois « Ouvrir les Réglages », posés quand la boîte d'envoi refuse
 *     (`refusBoite`) ou que l'agenda échoue (`echecAgenda`).
 *
 * Tous les cinq menaient donc à un écran où ni les modèles, ni la signature,
 * ni la boîte d'envoi ne sont visibles. Le lien le plus explicite du lot
 * s'appelle « Modifier mes modèles » : il ouvrait la page des mots de passe.
 *
 * CE QUE CE VERROU MESURE, et pourquoi il vise la classe et non les cinq
 * lignes : tout `href` vers `/reglages` doit nommer son onglet. Un sixième
 * lien écrit demain retomberait sur Compte en silence, et rien à l'écran ne
 * dirait que la page s'est ouverte au mauvais endroit.
 *
 * EXTENSION : les liens des modales
 * sont passés de `<a href>` à `<Link to>` (react-router), pour naviguer sans
 * recharger la page. Le verrou lit donc `href=` ET `to=` : un lien ne sort pas
 * de sa portée en changeant d'écriture. Seul `<a target="_blank">` reste un
 * `href` (ouvre un onglet, le brouillon de la modale survit).
 *
 * HORS PÉRIMÈTRE, volontairement : l'entrée du rail de navigation
 * (`AppSidebar.tsx`), exclue par son fichier. Elle est l'entrée GÉNÉRIQUE des
 * Réglages : elle n'a pas de destination particulière, Compte est son onglet
 * légitime.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const racineSrc = resolve(__dirname, "..");

/** L'entrée générique du rail : le seul lien nu légitime. */
const ENTREE_GENERIQUE = join("components", "AppSidebar.tsx");

/** Le code de l'app : ni les tests, ni `components/ui` (shadcn livré), ni
 *  l'entrée générique du rail. */
function fichiersDuCode(dossier = racineSrc): string[] {
  const trouves: string[] = [];
  for (const entree of readdirSync(dossier, { withFileTypes: true })) {
    const chemin = join(dossier, entree.name);
    if (entree.isDirectory()) {
      if (entree.name === "test" || entree.name === "ui") continue;
      trouves.push(...fichiersDuCode(chemin));
    } else if (/\.tsx?$/.test(entree.name) && !chemin.endsWith(ENTREE_GENERIQUE)) {
      trouves.push(chemin);
    }
  }
  return trouves;
}

/** Les onglets de la page, dans l'ordre où elle les pose. */
const ONGLETS = ["compte", "mails", "cabinet"];

/** Les rubriques du rail secondaire, par
 *  onglet : un lien qui nomme l'onglet mais pas sa rubrique retombe sur la
 *  première rubrique de cet onglet, pas forcément la bonne carte. */
const RUBRIQUES_PAR_ONGLET: Record<string, string[]> = {
  compte: ["mot-de-passe", "cles-api", "signature-electronique"],
  mails: ["boite-gmail", "signature", "modeles"],
  cabinet: ["seuils-adequation", "hypotheses-bilan"],
};

/** `href="/reglages..."` ou `to="/reglages..."` : l'adresse et sa requête. */
const LIEN_REGLAGES = /\b(?:href|to)="(\/reglages[^"]*)"/g;

function liensTrouves(): { fichier: string; ligne: number; url: string }[] {
  const trouves: { fichier: string; ligne: number; url: string }[] = [];
  for (const chemin of fichiersDuCode()) {
    readFileSync(chemin, "utf-8").split("\n").forEach((ligne, i) => {
      for (const trouve of ligne.matchAll(LIEN_REGLAGES)) {
        trouves.push({
          fichier: chemin.slice(racineSrc.length + 1),
          ligne: i + 1,
          url: trouve[1],
        });
      }
    });
  }
  return trouves;
}

describe("les liens vers les Réglages nomment leur onglet", () => {
  it("le dépôt en porte, sinon ce verrou ne mesure rien", () => {
    // Un verrou qui ne trouve aucun lien passerait pour vert alors qu'il
    // n'a rien lu (renommage de dossier, changement d'écriture du JSX).
    expect(liensTrouves().length).toBeGreaterThanOrEqual(4);
  });

  it("les liens des modales naviguent sans recharger la page", () => {
    // Un `<a href>` vers une route interne recharge l'application entière
    // depuis une modale : la navigation reste interne.
    // Seul un lien qui ouvre un nouvel onglet garde `href`.
    const fautifs: string[] = [];
    for (const chemin of fichiersDuCode()) {
      const source = readFileSync(chemin, "utf-8");
      // La balise ouvrante entière (`<a` jusqu'à son `>`), sur une ou
      // plusieurs lignes : le `target` se lit dans la balise qui porte le
      // `href`, pas dans un commentaire ou un `<a>` voisin.
      for (const balise of source.matchAll(/<a\b[^>]*>/g)) {
        if (!/\bhref="\/reglages/.test(balise[0])) continue;
        if (/\btarget="_blank"/.test(balise[0])) continue;
        const ligne = source.slice(0, balise.index).split("\n").length;
        fautifs.push(`${chemin.slice(racineSrc.length + 1)}:${ligne}`);
      }
    }
    expect(
      fautifs,
      "un lien interne vers /reglages s'écrit <Link to>, pas <a href> ; seul un <a target=\"_blank\"> garde href",
    ).toEqual([]);
  });

  it("aucun lien nu : chacun porte un ?section= connu", () => {
    const fautifs = liensTrouves().filter(({ url }) => {
      const section = new URLSearchParams(url.split("?")[1] ?? "").get("section");
      return section === null || !ONGLETS.includes(section);
    });
    expect(
      fautifs.map((f) => `${f.fichier}:${f.ligne} ${f.url}`),
      "un lien vers /reglages doit nommer son onglet (?section=compte|mails|cabinet) : sans lui, Radix ouvre Compte et le contenu visé n'est pas monté",
    ).toEqual([]);
  });

  /* Extension (rail secondaire) : l'onglet ne
     suffit plus. Sans ?rubrique=, la page retombe sur la première rubrique
     de l'onglet visé - « Modifier mes modèles » ouvrirait la boîte Gmail. */
  it("aucun lien nu : chacun porte aussi un ?rubrique= connu pour son onglet", () => {
    const fautifs = liensTrouves().filter(({ url }) => {
      const params = new URLSearchParams(url.split("?")[1] ?? "");
      const section = params.get("section");
      const rubrique = params.get("rubrique");
      if (section === null || !ONGLETS.includes(section)) return true;
      return rubrique === null || !RUBRIQUES_PAR_ONGLET[section].includes(rubrique);
    });
    expect(
      fautifs.map((f) => `${f.fichier}:${f.ligne} ${f.url}`),
      "un lien vers /reglages doit nommer sa rubrique (?rubrique=), connue de son onglet",
    ).toEqual([]);
  });

  it("les liens du CRM visent l'onglet Mails", () => {
    // Modèles, signature et boîte d'envoi vivent tous là : c'est la seule
    // destination correcte pour un lien posé depuis un écran de mail.
    const crm = liensTrouves().filter((l) => l.fichier.startsWith("components/crm/"));
    expect(crm.length).toBeGreaterThanOrEqual(3);
    for (const lien of crm) {
      expect(lien.url, `${lien.fichier}:${lien.ligne}`).toContain("section=mails");
    }
  });
});
