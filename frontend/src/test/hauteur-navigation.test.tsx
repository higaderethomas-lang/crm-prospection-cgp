/**
 * LA NAVIGATION TIENT DANS L'ÉCRAN, sans défiler ni dérouler : pas de menu à
 * dérouler pour voir tous les onglets d'une fiche prospect, ni à descendre
 * pour voir le dernier, Drive.
 *
 * À 1280x800 (676 px utiles sous la barre de Chrome), un menu de fiche qui
 * descendrait à 819 px sans coller, ou une barre latérale de l'application
 * qui défilerait, sont ce que cette garde empêche.
 *
 * jsdom ne mesure rien : la garde CALCULE la hauteur à partir des classes
 * Tailwind rendues (hauteurs `h-*`, marges, écarts), sur les listes réelles
 * des deux fiches et sur le rail d'un administrateur. Chaque pièce qui fait la
 * hauteur doit DÉCLARER la sienne (`h-*`) : une entrée qui retomberait sur un
 * rembourrage (`py-*`) sort du calcul, et le test échoue en le disant.
 *
 * Le bandeau de la fiche pleine largeur, le menu dessous. Pas de barre de
 * défilement propre au menu : il garde des lignes fixes, défile avec la page
 * et colle par le bas quand il dépasse l'écran. 36 px par ligne et 16 entre
 * groupes (40 et 24 seraient trop écartés). Le rail de
 * l'application, lui, tient dans l'écran (`--rail-ligne`, `--rail-groupe`).
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AppSidebar } from "@/components/AppSidebar";
import { IndicateurCirculaire } from "@/components/crm/BadgesPilotageCgp";
import {
  GRILLE_FICHE, MenuFiche, RANGEE_FICHE, decalageCollant, type EntreeMenu,
} from "@/components/crm/MenuFiche";
import { BANDEAU_FICHE } from "@/lib/entete-fiche";
import { SidebarProvider } from "@/components/ui/sidebar";
import { sectionsSociete } from "@/lib/sections-societe";
import { sectionsVisiblesDuMenu } from "@/pages/FicheClient";

const sectionsDuMenu = (_complet: boolean) => sectionsVisiblesDuMenu({ ongletProfessionnel: true, presentation: false });

vi.mock("@/hooks/useMoi", () => ({ useMoi: () => ({ data: { role_global: "admin_groupe" } }) }));

/** 1280x800 moins la barre de Chrome (mesuré). */
const HAUTEUR_UTILE = 676;
/** Ce qui reste libre sous la dernière entrée, au minimum. */
const MARGE_BASSE = 12;
/** La plus petite cible de clic admise (gabarit Apple d'une ligne de barre latérale). */
const CIBLE_MIN = 28;

const source = (chemin: string) => readFileSync(resolve(__dirname, "..", chemin), "utf8");

/* ─── Lecture des classes ─── */

/** Les paliers qui valent à 1280 et 1440 px, du plus faible au plus fort
 *  (`xl:` part de 1280 px, `2xl:` de 1536). */
const PALIERS = ["", "sm:", "md:", "lg:", "xl:"];

/** Les variables CSS du rail, résolues pour la hauteur d'écran testée. */
const variablesCss: Record<string, number> = {};

function pixels(valeur: string): number {
  if (valeur === "px") return 1;
  const variable = /^\[var\((--[\w-]+)\)\]$/.exec(valeur);
  if (variable) {
    const v = variablesCss[variable[1]];
    if (v == null) throw new Error(`variable CSS non résolue : ${variable[1]}`);
    return v;
  }
  const crochets = /^\[(\d+(?:\.\d+)?)(px|rem)\]$/.exec(valeur);
  if (crochets) return Number(crochets[1]) * (crochets[2] === "rem" ? 16 : 1);
  const n = Number(valeur);
  if (Number.isNaN(n)) throw new Error(`valeur Tailwind illisible : ${valeur}`);
  return n * 4;
}

/**
 * La valeur d'une propriété Tailwind (`h`, `gap`, `space-y`, ...) telle
 * qu'elle vaut sur un écran large : le jeton du palier le plus fort l'emporte.
 * `variantes` ajoute des préfixes (ex. l'état replié du rail) plus forts que
 * les paliers. Renvoie `null` si l'élément ne la déclare pas.
 */
function lire(el: Element, proprietes: string[], variantes: string[] = []): number | null {
  const prefixes = [...PALIERS, ...variantes];
  let meilleur: { rang: number; valeur: number } | null = null;
  for (const jeton of (el.getAttribute("class") ?? "").split(/\s+/)) {
    for (const [rang, prefixe] of prefixes.entries()) {
      if (prefixe !== "" && !jeton.startsWith(prefixe)) continue;
      const reste = jeton.slice(prefixe.length).replace(/^!/, "");
      if (prefixe === "" && reste.includes(":")) continue;
      for (const p of proprietes) {
        const m = new RegExp(`^(-?)${p.replace(/[-[\]]/g, "\\$&")}-(.+)$`).exec(reste);
        if (!m || reste.slice(m[1].length + p.length + 1).includes(":")) continue;
        let v: number;
        try {
          v = pixels(m[2]);
        } catch {
          continue;
        }
        if (m[1] === "-") v = -v;
        if (!meilleur || rang >= meilleur.rang) meilleur = { rang, valeur: v };
      }
    }
  }
  return meilleur?.valeur ?? null;
}

/** La hauteur déclarée d'un élément (un `min-h-*` plus grand l'emporte) ;
 *  échoue s'il n'en déclare pas. */
function hauteur(el: Element, variantes: string[] = []): number {
  const h = lire(el, ["h", "size"], variantes);
  if (h == null) {
    throw new Error(`hauteur non déclarée (h-*) : <${el.tagName.toLowerCase()} class="${el.getAttribute("class")}">`);
  }
  return Math.max(h, lire(el, ["min-h"], variantes) ?? 0);
}

const rembourrageVertical = (el: Element) =>
  (lire(el, ["pt", "py", "p"]) ?? 0) + (lire(el, ["pb", "py", "p"]) ?? 0);
const ecart = (el: Element) => lire(el, ["gap-y", "gap", "space-y"]) ?? 0;

/* ─── Menu de fiche ─── */

/**
 * LE CAS MAXIMAL, ÉNUMÉRÉ : toutes les combinaisons de ce qui fait varier le
 * menu de la fiche personne (client ou prospect, Patrimoine professionnel ou
 * non, présentation client ou non ; le rôle n'y entre pas), et la plus longue.
 */
function casMaximalFichePersonne(): EntreeMenu<string>[] {
  const combinaisons = [false, true].flatMap((ongletProfessionnel) =>
    [false, true].map((presentation) =>
      sectionsVisiblesDuMenu({ ongletProfessionnel, presentation })),
  );
  expect(combinaisons).toHaveLength(4);
  return combinaisons.reduce((max, c) => (c.length > max.length ? c : max));
}

function afficherMenu<T extends string>(sections: EntreeMenu<T>[]) {
  return render(
    <MenuFiche
      sections={sections}
      active={sections[0].id}
      onChange={() => {}}
      /* Une pastille sur CHAQUE entrée (la fiche en pose sur Drive et la
         conformité) : l'entrée garde sa hauteur déclarée. */
      badge={() => <span className="ml-auto rounded-full bg-accent px-1.5 typo-micro">9</span>}
      /* L'anneau de complétude dans l'intertitre du bilan. */
      enteteDeGroupe={(g) => (g === "Bilan patrimonial" ? <IndicateurCirculaire pct={64} /> : null)}
    />,
  );
}

/**
 * La pile du menu : ses enfants FLEX, groupes et conteneurs d'entrées étant
 * en `contents`. Chaque pièce est marquée : un bloc ajouté sans marqueur
 * sortirait du calcul sans le dire.
 */
function pileDuMenu(colonne: Element) {
  const nav = colonne.querySelector(":scope > nav")!;
  for (const e of colonne.children) if (e !== nav) expect(e.className).toContain("lg:hidden");
  const intertitres: Element[] = [];
  const entrees: Element[] = [];
  for (const groupe of nav.children) {
    expect(groupe.hasAttribute("data-menu-groupe")).toBe(true);
    expect(groupe.className.split(/\s+/)).toContain("contents");
    const [intertitre, conteneur, ...reste] = [...groupe.children];
    expect(reste).toHaveLength(0);
    expect(intertitre.hasAttribute("data-menu-intertitre")).toBe(true);
    expect(conteneur.hasAttribute("data-menu-entrees")).toBe(true);
    expect(conteneur.className.split(/\s+/)).toContain("contents");
    intertitres.push(intertitre);
    for (const e of conteneur.children) {
      expect(e.hasAttribute("data-menu-entree")).toBe(true);
      entrees.push(e);
    }
  }
  return { nav, intertitres, entrees };
}

describe("Le menu de fiche : lignes fixes, aucun défilement propre, il suit la page", () => {
  const cas: [string, EntreeMenu<string>[]][] = [
    ["fiche prospect, cas maximal", casMaximalFichePersonne()],
    ["fiche prospect", sectionsDuMenu(false)],
    ["fiche société", sectionsSociete],
  ];

  it.each(cas)("%s : 36 px par entrée, qui ne rétrécissent pas, 16 px entre groupes", (_nom, sections) => {
    const { container } = afficherMenu(sections);
    const colonne = container.querySelector("[data-menu-colonne]")!;
    const { nav, intertitres, entrees } = pileDuMenu(colonne);
    expect(entrees).toHaveLength(sections.length);
    for (const e of entrees) {
      expect(lire(e, ["h"])).toBe(36);
      expect(lire(e, ["min-h"]), "plus de plancher : la ligne ne rétrécit pas").toBeNull();
      expect(e.className.split(/\s+/)).toContain("shrink-0");
      expect(e.className).toContain("text-sm");
    }
    intertitres.slice(1).forEach((t) => expect(lire(t, ["mt"])).toBe(16));
    /* Un peu de place sous Drive. */
    expect(lire(nav, ["pb"])).toBe(32);
  });

  it("aucune barre de défilement dans le menu : ni overflow, ni hauteur bornée", () => {
    /* « Je veux pas une barre pour scroller sur la partie activité, bilan
       pat, patrimoine [...] Si je scrolle la page, je vais trouver le Drive
       en bas ». */
    const { container } = afficherMenu(casMaximalFichePersonne());
    const nav = container.querySelector("[data-menu-pile]") as HTMLElement;
    expect(nav.className).not.toMatch(/overflow|max-h-/);
    expect(nav.style.maxHeight).toBe("");
    /* Le code seul, commentaires retirés : un commentaire peut citer l'ancien
       défilement sans faire échouer la garde. */
    const code = source("components/crm/MenuFiche.tsx").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
    expect(code).not.toMatch(/maxHeight|overflow-y-auto|min-h-7/);
  });

  it("monté dans le cadre qui défile, le menu reçoit son décalage (`top` négatif)", () => {
    /* jsdom ne mesure rien : on pose les hauteurs, et on vérifie que le
       crochet trouve le cadre (`overflow-y: auto`) et écrit `top` sur le nav. */
    const hauteurs = vi.spyOn(HTMLElement.prototype, "offsetHeight", "get")
      .mockImplementation(function (this: HTMLElement) { return this.hasAttribute("data-menu-pile") ? 896 : 0; });
    const cadres = vi.spyOn(HTMLElement.prototype, "clientHeight", "get")
      .mockImplementation(function (this: HTMLElement) { return this.tagName === "MAIN" ? 749 : 0; });
    const sections = casMaximalFichePersonne();
    const { container } = render(
      <main style={{ overflowY: "auto", paddingTop: "24px", paddingBottom: "24px" }}>
        <MenuFiche sections={sections} active={sections[0].id} onChange={() => {}} />
      </main>,
    );
    const nav = container.querySelector("[data-menu-pile]") as HTMLElement;
    expect(nav.style.top).toBe(`${701 - 896}px`);
    hauteurs.mockRestore();
    cadres.mockRestore();
  });

  it("l'anneau de complétude (28 px) ne déborde que vers le haut, jamais dans l'entrée d'en dessous", () => {
    /* La jauge 100 % ne touche pas « État civil et famille ». Centré sur un
       intertitre de 16 px, l'anneau entrerait de 6 px dans l'entrée.
       Remonté de `-mt-1`, son bas affleure celui de l'intertitre. */
    const { container } = afficherMenu(casMaximalFichePersonne());
    const anneau = container.querySelector('[data-testid="indicateur-circulaire"]')!;
    const enveloppe = anneau.closest("[data-menu-entete-groupe]")!;
    const intertitre = anneau.closest("[data-menu-intertitre]")!;
    const remontee = -(lire(enveloppe, ["mt"]) ?? 0);
    const hautDeLAnneau = (hauteur(intertitre) - (hauteur(anneau) - remontee)) / 2 - remontee;
    const debordBas = hautDeLAnneau + hauteur(anneau) - hauteur(intertitre);
    expect(debordBas, "débord sous l'intertitre").toBeLessThanOrEqual(0);
    /* Le débord du haut tient dans l'écart avec le groupe d'avant. */
    expect(lire(intertitre, ["mt"]) ?? 0).toBeGreaterThanOrEqual(-hautDeLAnneau);
  });

  it("les intertitres gardent un texte d'au moins 12 px", () => {
    const { container } = afficherMenu(sectionsDuMenu(true));
    for (const intertitre of container.querySelectorAll("[data-menu-intertitre] p")) {
      expect(intertitre.className).toMatch(/\btypo-micro\b|\btext-xs\b/);
      expect(intertitre.className).not.toMatch(/text-\[(10|11)px\]|text-\[0\.(625|6875)rem\]/);
    }
  });

  it("plus haut que l'écran, le menu colle par le bas (Drive en vue) ; plus court, en haut", () => {
    const cadre = document.createElement("main");
    cadre.style.paddingTop = "24px";
    cadre.style.paddingBottom = "24px";
    Object.defineProperty(cadre, "clientHeight", { value: 749 });
    const nav = document.createElement("nav");
    Object.defineProperty(nav, "offsetHeight", { value: 896, configurable: true });
    /* 749 - 48 de gouttières = 701 visibles : le menu remonte de 195 px une
       fois collé, son bas (Drive et la place dessous) au bas du cadre. */
    expect(decalageCollant(nav, cadre)).toBe(701 - 896);
    Object.defineProperty(nav, "offsetHeight", { value: 500 });
    expect(decalageCollant(nav, cadre)).toBe(0);
  });

  it("le menu colle, dans une colonne qui s'étire le long du contenu", () => {
    const { container } = afficherMenu(sectionsSociete);
    const colonne = container.querySelector("[data-menu-colonne]")!;
    const nav = colonne.querySelector(":scope > nav")!;
    expect(nav.className).toContain("lg:sticky");
    expect(nav.className).toContain("lg:top-0");
    /* `self-start` sur la colonne l'arrêterait à la hauteur du menu : il ne
       collerait plus au-delà. */
    expect(colonne.className).not.toContain("self-start");
    expect(colonne.className).toContain("lg:col-start-1");
  });

  it("les rails collés du contenu se comptent du bord intérieur du cadre (`top-0`)", () => {
    for (const chemin of ["components/crm/MenuFiche.tsx", "components/reglages/RailReglages.tsx"]) {
      const code = source(chemin);
      expect(code, chemin).toMatch(/className="[^"]*\blg:sticky\b/);
      expect(code, chemin).toMatch(/className="[^"]*\blg:top-0\b/);
      expect(code, chemin).not.toMatch(/\blg:top-(?!0\b)/);
    }
  });

  it("le cadre de l'appli défile, et lui seul : sinon `sticky` ne colle jamais", () => {
    const layout = source("components/AppLayout.tsx");
    expect(layout).toMatch(/className="[^"]*\bh-svh\b[^"]*\boverflow-hidden\b/);
    expect(layout).toMatch(/<main className="[^"]*\bmin-h-0\b[^"]*\boverflow-auto\b/);
  });

  it("les deux fiches : bandeau pleine largeur fermé par un filet, menu et contenu dessous", () => {
    expect(GRILLE_FICHE).toContain("lg:[&>*]:col-span-2");
    expect(RANGEE_FICHE).toContain("lg:contents");
    expect(BANDEAU_FICHE).toContain("border-b");
    for (const page of ["pages/FicheClient.tsx", "pages/FicheSociete.tsx"]) {
      const code = source(page);
      expect(code, page).toContain("className={GRILLE_FICHE}");
      expect(code, page).toContain("className={RANGEE_FICHE}");
      expect(code, page).toContain("<header className={BANDEAU_FICHE}>");
      expect(code, page).toMatch(/className="[^"]*\blg:col-start-2\b/);
      /* Un seul filet : plus de `border-t` sur la rangée des rattachements. */
      const bandeau = code.slice(code.indexOf("<header className={BANDEAU_FICHE}>"), code.indexOf("</header>"));
      expect(bandeau, page).not.toMatch(/className="[^"]*\bborder-t\b/);
    }
  });
});

/* ─── Barre latérale de l'application ─── */

function hauteurRail(racine: Element, replie: boolean): number {
  const variantes = replie ? ["group-data-[collapsible=icon]:"] : [];
  const tete = racine.querySelector('[data-sidebar="header"]')!;
  const contenu = racine.querySelector('[data-sidebar="content"]')!;
  const pied = racine.querySelector('[data-sidebar="footer"]')!;

  const enfantsDe = (el: Element) => [...el.children].filter((c) => !c.classList.contains("sr-only"));
  const pile = (el: Element, morceaux: number[]) =>
    rembourrageVertical(el) + morceaux.reduce((s, n) => s + n, 0) + ecart(el) * (morceaux.length - 1);
  const menu = (ul: Element) =>
    pile(ul, [...ul.querySelectorAll('[data-sidebar="menu-button"]')].map((b) => hauteur(b, variantes)));

  const hTete = pile(tete, enfantsDe(tete).map((e) => hauteur(e.matches("a") ? e : e.querySelector("a")!)));

  const groupes = [...contenu.querySelectorAll('[data-sidebar="group"]')];
  const hContenu = pile(contenu, groupes.map((g) => {
    const libelle = g.querySelector('[data-sidebar="group-label"]')!;
    /* Replié, le libellé se retire par une marge négative égale à sa hauteur. */
    const hLibelle = hauteur(libelle) + (replie ? lire(libelle, ["mt"], variantes) ?? 0 : 0);
    return pile(g, [hLibelle, menu(g.querySelector('[data-sidebar="menu"]')!)]);
  }));

  const hPied = pile(pied, enfantsDe(pied).map((e) => (e.matches("ul") ? menu(e) : hauteur(e))));
  return hTete + hContenu + hPied;
}

function afficherRail(deploye: boolean) {
  return render(
    <MemoryRouter>
      <SidebarProvider defaultOpen={deploye}>
        <AppSidebar />
      </SidebarProvider>
    </MemoryRouter>,
  );
}

/**
 * Les deux formules de `index.css`, recalculées pour une hauteur d'écran :
 * `clamp(min, val, max)` et `100svh` = la hauteur utile.
 */
const borne = (min: number, v: number, max: number) => Math.min(max, Math.max(min, v));
function variablesDuRail(hauteurEcran: number) {
  const ligne = borne(32, (hauteurEcran - 304) / 12, 40);
  const groupe = borne(8, (hauteurEcran - 256 - 12 * ligne) / 2, 24);
  return { "--rail-ligne": ligne, "--rail-groupe": groupe };
}

describe("la barre latérale s'étale sur l'écran, sans défiler", () => {
  it("les formules du rail sont celles que la garde recalcule", () => {
    const css = source("index.css");
    expect(css).toContain("--rail-ligne: clamp(2rem, calc((100svh - 304px) / 12), 2.5rem);");
    expect(css).toContain(
      "--rail-groupe: clamp(0.5rem, calc((100svh - 256px - 12 * var(--rail-ligne)) / 2), 1.5rem);",
    );
  });

  it.each([
    ["1280x800", HAUTEUR_UTILE],
    ["fenêtre de portable (805 px utiles)", 805],
    ["fenêtre de portable agrandie (861 px utiles)", 861],
    ["1920x1080", 960],
  ])("%s : compte administrateur, déployé et replié, tout au-dessus du bas de l'écran", (_nom, ecran) => {
    Object.assign(variablesCss, variablesDuRail(ecran));
    for (const deploye of [true, false]) {
      const { container, unmount } = afficherRail(deploye);
      /* Les quatre entrées d'administration sont là : la garde porte sur le pire cas. */
      expect(container.querySelectorAll('[data-sidebar="content"] [data-sidebar="menu-button"]')).toHaveLength(2);
      const total = hauteurRail(container, !deploye);
      expect(total, `la barre fait ${total} px pour ${ecran} utiles`).toBeLessThanOrEqual(ecran - MARGE_BASSE);
      unmount();
    }
  });

  it("desserré dès qu'il y a la place : 40 px par entrée et 24 entre groupes sur une fenêtre de portable", () => {
    /* Pas de bloc inutilisé sous « Réduire » : 32 px par entrée et 8 entre
       groupes laisseraient 161 px vides à 805 px. */
    expect(variablesDuRail(805)).toEqual({ "--rail-ligne": 40, "--rail-groupe": 24 });
    expect(variablesDuRail(HAUTEUR_UTILE)["--rail-ligne"]).toBe(32);
    expect(variablesDuRail(HAUTEUR_UTILE)["--rail-groupe"]).toBeGreaterThan(8);
  });

  it("chaque entrée du rail déployé est une cible d'au moins 28 px, libellés de groupe à 12 px", () => {
    Object.assign(variablesCss, variablesDuRail(HAUTEUR_UTILE));
    const { container } = afficherRail(true);
    for (const bouton of container.querySelectorAll('[data-sidebar="menu-button"]')) {
      expect(hauteur(bouton)).toBeGreaterThanOrEqual(CIBLE_MIN);
    }
    for (const libelle of container.querySelectorAll('[data-sidebar="group-label"]')) {
      expect(libelle.className).toMatch(/\btext-xs\b/);
      expect(libelle.className).not.toMatch(/text-\[(10|11)px\]|text-\[0\.(625|6875)rem\]/);
    }
  });

  it("sur mobile, les entrées gardent 44 px : c'est un doigt, pas un pointeur", () => {
    const { container } = afficherRail(true);
    const bouton = container.querySelector('[data-sidebar="menu-button"]')!;
    expect(bouton.className).toMatch(/(^|\s)h-11(\s|$)/);
  });
});
