/**
 * L'alignement des montants.
 *
 * - Dans tous les blocs d'actifs, une seule colonne de montants,
 *   alignée à droite, à la verticale du sous-total du bloc (345 000 €,
 *   225 000 € et 150 000 € sous 720 000 €) ; Dupliquer et la corbeille dans
 *   une colonne fixe sous « Ajouter ». Ces montants sont un peu plus grands,
 *   en gras.
 * - Même règle pour les crédits, capital restant dû et mensualité
 *   chacun à la verticale de son total (Passif total, Total des mensualités).
 * - Plus d'encart « Mensualités qui se libèrent ».
 * - L'en-tête « Par mois » devient « Mensualités ».
 *
 * jsdom ne mesure rien : l'alignement se garde par la STRUCTURE. La ligne et
 * le total d'un bloc ont le même encart (bordure, 12 px de chaque côté), la
 * même colonne d'actions au bord droit (même largeur, même écart) et le
 * montant collé au bord droit de ce qui reste : leurs bords droits tombent
 * donc au même pixel, quelle que soit la largeur.
 *
 * Personnages du roster fictif fermé : Bernard et Wilfrid.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { ModePresentationContext } from "@/components/commun/ModePresentation";
import { BlocCredits } from "@/components/crm/BlocCredits";
import { BlocPlacements, type LignePlacement } from "@/components/crm/BlocPlacements";
import {
  CELLULE_MONTANT, CLASSES_LIGNE_RESUME, ENCART_LIGNE, TotalEtAjoutDuBloc,
} from "@/components/crm/LigneResume";
import { EtiquetteDetenteur, LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { CardContent, CardHeader } from "@/components/ui/card";
import { syntheseCredits, type Credit } from "@/lib/bilan-credits";
import type { ParametresBilan } from "@/lib/bilan-revenus";
import type { ReferentielBilan } from "@/lib/bilan-revenus";
import { euros, jourDeParis } from "@/lib/formats";

const source = (chemin: string) => readFileSync(resolve(__dirname, "..", chemin), "utf-8");
const sansEspaces = (texte: string | null | undefined) => (texte ?? "").replace(/\s/g, " ");
const classes = (el: Element) => el.className.split(/\s+/);

/** Les colonnes d'un `grid-cols-[...]` sans requête de conteneur. */
const colonnes = (classe: string) => {
  const m = /(?:^|\s)grid-cols-\[([^\]]+)\]/.exec(classe);
  return m ? m[1].split("_") : [];
};

/** Un bloc d'actifs comme à l'écran : l'en-tête (total, Ajouter), puis les lignes. */
function BlocActifs({ montants, presentation = false }: { montants: (number | null)[]; presentation?: boolean }) {
  const total = montants.reduce<number>((s, m) => s + (m ?? 0), 0);
  return (
    <ModePresentationContext.Provider value={presentation}>
      <div data-testid="entete-bloc">
        <TotalEtAjoutDuBloc total={total !== 0 ? euros(total) : null} ajout={<BoutonAjouter onClick={() => {}} />} />
      </div>
      {montants.map((m, rang) => (
        <LigneActif
          key={rang} id={`l-${rang}`} nom={`Actif ${rang + 1}`} titre={`Actif ${rang + 1}`}
          sousTitre={rang === 1 ? "Banque Exemple" : undefined}
          etiquette={rang === 1 ? <EtiquetteDetenteur libelle="Bernard" /> : undefined}
          complement={rang === 2 ? <p data-testid="complement">Crédit · reste 120 000 €</p> : undefined}
          montant={m !== null && m > 0 ? euros(m) : <span className="font-normal text-muted-foreground">-</span>}
          surOuvrir={() => {}} surDupliquer={() => {}} surSupprimer={() => {}}
        />
      ))}
    </ModePresentationContext.Provider>
  );
}

/** La cellule du montant d'une ligne d'actif : le dernier enfant de la zone. */
const celluleMontant = (ligne: HTMLElement) => {
  const zone = ligne.querySelector("[data-grille-ligne]")!.firstElementChild as HTMLElement;
  return zone.lastElementChild as HTMLElement;
};

describe("la ligne et le total d'un bloc d'actifs sur les mêmes colonnes", () => {
  it("même encart, même colonne d'actions au bord droit, même écart : les bords droits coïncident", () => {
    render(<BlocActifs montants={[345000, 225000, 150000]} />);
    const total = screen.getByTestId("entete-bloc").querySelector("[data-total-bloc]") as HTMLElement;
    const grilleTotal = total.firstElementChild as HTMLElement;
    for (const ligne of screen.getAllByTestId("ligne-actif")) {
      // L'encart : bordure de 1 px et 12 px de chaque côté, sur les deux.
      for (const c of ENCART_LIGNE.split(" ")) {
        expect(classes(ligne)).toContain(c);
        expect(classes(total)).toContain(c);
      }
      const grille = ligne.querySelector("[data-grille-ligne]") as HTMLElement;
      // Deux colonnes : ce qui se lit, puis les actions, de la même largeur que celle d'« Ajouter ».
      expect(colonnes(grille.className)).toEqual(["minmax(0,1fr)", "6rem"]);
      expect(colonnes(grilleTotal.className).at(-1)).toBe("6rem");
      expect(classes(grille)).toContain("gap-x-4");
      expect(classes(grilleTotal)).toContain("gap-x-4");
      // Le montant au bord droit de la zone : sa colonne est la dernière, à largeur de contenu.
      const zone = grille.firstElementChild as HTMLElement;
      expect(colonnes(zone.className)).toEqual(["minmax(0,1fr)", "auto"]);
      expect(celluleMontant(ligne).className).toBe(CELLULE_MONTANT);
    }
    // Le total, lui aussi à largeur de contenu et calé à droite.
    expect(colonnes(grilleTotal.className)).toEqual(["auto", "6rem"]);
    expect(classes(grilleTotal.firstElementChild!)).toContain("text-right");
    // Le total d'un bloc ne porte pas de conteneur de requête : il prendrait une largeur nulle.
    expect(total.className).not.toMatch(/container-type/);
  });

  it.each([
    ["l'exemple à trois lignes", ["345 000", "225 000", "150 000"], "720 000 €", ["345 000 €", "225 000 €", "150 000 €"]],
    ["une ligne", ["345 000"], "345 000 €", ["345 000 €"]],
    ["un montant à 8 chiffres", ["12 345 678", "1", "150 000"], "12 495 679 €", ["12 345 678 €", "1 €", "150 000 €"]],
    ["un montant vide", ["", "225 000", "150 000"], "375 000 €", ["-", "225 000 €", "150 000 €"]],
    // Un encours négatif n'a pas de sens ; la ligne dit « - », le total ne le retranche pas.
    ["un montant négatif", ["-5000", "225 000", "150 000"], "375 000 €", ["-", "225 000 €", "150 000 €"]],
  ] as const)("le vrai bloc (supports financiers), %s : le total en tête, chaque montant sous lui", (_cas, encours, total, lignes) => {
    const enNombre = (t: string) => Number(t.replace(/\s/g, "")) || 0;
    const placements: LignePlacement[] = encours.map((e, rang) => ({
      type: "Assurance-vie", libelle: `Contrat ${rang + 1}`, etablissement: rang === 1 ? "Banque Exemple" : "", encours: e, dateOuverture: "", bloc: "investie" as const,
    }));
    render(
      <BlocPlacements
        bloc="investie" icone={null} placements={placements} ouvert={null} enNombre={enNombre}
        classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={() => {}} surFermer={() => {}} surMaj={() => {}} surDupliquer={() => {}} surSupprimer={() => {}}
        surAjouter={() => {}} lectureSeule={false}
      />,
    );
    const enTete = document.querySelector("[data-total-bloc] > div") as HTMLElement;
    expect(sansEspaces(enTete.firstElementChild!.textContent)).toBe(total);
    expect(within(enTete.lastElementChild as HTMLElement).getByRole("button", { name: /Ajouter/ })).toBeInTheDocument();
    const rendues = screen.getAllByTestId("ligne-actif");
    expect(rendues.map((l) => sansEspaces(celluleMontant(l).textContent))).toEqual(lignes);
    for (const ligne of rendues) {
      expect(celluleMontant(ligne).className).toBe(CELLULE_MONTANT);
      expect(colonnes(ligne.querySelector("[data-grille-ligne]")!.className)).toEqual(["minmax(0,1fr)", "6rem"]);
    }
  });

  /* En disponibilités, un négatif est un
     découvert ; il se lit sur sa ligne et se déduit, l'addition se lit. */
  it("disponibilités : un compte courant à découvert, -2 000 + 50 000 = 48 000 €", () => {
    const placements: LignePlacement[] = [
      { type: "Compte courant", etablissement: "", encours: "-2000", dateOuverture: "", bloc: "disponibilites" },
      { type: "Livret A", etablissement: "", encours: "50000", dateOuverture: "", bloc: "disponibilites" },
    ];
    render(
      <BlocPlacements
        bloc="disponibilites" icone={null} placements={placements} ouvert={null} enNombre={(t) => Number(t) || 0}
        classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={() => {}} surFermer={() => {}} surMaj={() => {}} surDupliquer={() => {}} surSupprimer={() => {}}
        surAjouter={() => {}} lectureSeule={false}
      />,
    );
    const enTete = document.querySelector("[data-total-bloc] > div") as HTMLElement;
    expect(sansEspaces(enTete.firstElementChild!.textContent)).toBe("48 000 €");
    // Le signe moins d'`Intl` (trait d'union ou U+2212 selon la version d'ICU) lu pareil.
    expect(screen.getAllByTestId("ligne-actif").map((l) => sansEspaces(celluleMontant(l).textContent).replace("−", "-")))
      .toEqual(["-2 000 €", "50 000 €"]);
  });

  it("l'alignement repose sur les mêmes marges de la carte en tête et dans le corps", () => {
    render(<><CardHeader data-testid="tete" className="pb-2" /><CardContent data-testid="corps" className="space-y-2" /></>);
    for (const id of ["tete", "corps"]) {
      const c = classes(screen.getByTestId(id));
      expect(c, id).toContain("p-6");
      expect(c.filter((x) => /^(px|pl|pr)-/.test(x)), id).toEqual([]);
    }
  });

  it("un montant à 8 chiffres reste d'un seul tenant : 12 345 678 €", () => {
    render(<BlocActifs montants={[12345678]} />);
    const cellule = celluleMontant(screen.getByTestId("ligne-actif"));
    expect(sansEspaces(cellule.textContent)).toBe("12 345 678 €");
    expect(classes(cellule)).toContain("whitespace-nowrap");
  });

  it("une ligne avec sous-ligne et complément : le montant reste dans sa colonne, le texte sous le nom", () => {
    render(<BlocActifs montants={[1000, 2000, 3000]} />);
    const [, avecSousLigne, avecComplement] = screen.getAllByTestId("ligne-actif");
    for (const ligne of [avecSousLigne, avecComplement]) {
      const zone = ligne.querySelector("[data-grille-ligne]")!.firstElementChild as HTMLElement;
      // Deux enfants seulement : le nom (et ce qu'il porte dessous), puis le montant.
      expect(zone.children).toHaveLength(2);
      expect(celluleMontant(ligne).className).toBe(CELLULE_MONTANT);
    }
    expect(within(avecSousLigne).getByTestId("sous-titre-ligne")).toHaveTextContent("Banque Exemple · Bernard");
    const nom = avecComplement.querySelector("[data-grille-ligne]")!.firstElementChild!.firstElementChild!;
    expect(within(nom as HTMLElement).getByTestId("complement")).toBeInTheDocument();
  });

  it("téléphone (ligne sous 22rem) : le montant passe sous le nom, toujours calé à droite", () => {
    // Une seule colonne pour la zone : son bord droit est celui de la colonne des montants.
    expect(CLASSES_LIGNE_RESUME.actifs.zone).toContain("[@container(max-width:22rem)]:grid-cols-1");
    expect(CELLULE_MONTANT).toContain("[@container(max-width:22rem)]:row-start-2");
    expect(CELLULE_MONTANT).not.toMatch(/items-start|text-left/);
    // Pas de débordement : le nom se coupe, aucune colonne n'a de minimum au-delà de son contenu.
    expect(CLASSES_LIGNE_RESUME.actifs.nom).toContain("min-w-0");
    expect(colonnes(CLASSES_LIGNE_RESUME.actifs.grille)[0]).toBe("minmax(0,1fr)");
  });

  it("en-tête au téléphone : le total et « Ajouter » passent à la ligne, calés à droite", () => {
    render(<BlocActifs montants={[1000]} />);
    const total = screen.getByTestId("entete-bloc").querySelector("[data-total-bloc]") as HTMLElement;
    expect(classes(total)).toContain("ml-auto");
  });

  it("appel 04:25-06:21 : les montants un peu plus grands (16 px au lieu de 14), en gras, comme le total", () => {
    expect(classes({ className: CELLULE_MONTANT } as Element)).toEqual(expect.arrayContaining(["text-base", "font-semibold", "tabular-nums", "text-right"]));
    expect(CELLULE_MONTANT).not.toMatch(/\btext-sm\b/);
    render(<BlocActifs montants={[1000]} />);
    const valeurTotal = screen.getByTestId("entete-bloc").querySelector("[data-total-bloc]")!.firstElementChild!.firstElementChild!;
    expect(classes(valeurTotal)).toEqual(expect.arrayContaining(["text-base", "font-semibold", "tabular-nums"]));
  });

  it("Dupliquer et la corbeille dans la colonne fixe, sous « Ajouter », calés à droite tous les deux", () => {
    render(<BlocActifs montants={[1000]} />);
    const total = screen.getByTestId("entete-bloc").querySelector("[data-total-bloc]")!.firstElementChild!;
    const caseAjouter = total.lastElementChild as HTMLElement;
    expect(within(caseAjouter).getByRole("button", { name: "Ajouter" })).toBeInTheDocument();
    expect(classes(caseAjouter)).toContain("justify-end");
    const actions = screen.getByTestId("ligne-actif").querySelector("[data-grille-ligne]")!.lastElementChild as HTMLElement;
    expect(classes(actions)).toContain("justify-end");
    expect(within(actions).getAllByRole("button").map((b) => b.getAttribute("aria-label")))
      .toEqual(["Dupliquer Actif 1", "Supprimer Actif 1"]);
  });

  it("présentation client : « Ajouter » reste et le total ne bouge pas", () => {
    render(<BlocActifs montants={[1000]} presentation />);
    expect(screen.getByRole("button", { name: "Ajouter" })).toBeInTheDocument();
    const total = screen.getByTestId("entete-bloc").querySelector("[data-total-bloc]")!.firstElementChild!;
    expect(colonnes(total.className).at(-1)).toBe("6rem");
    expect(total.children).toHaveLength(2);
    const grille = screen.getByTestId("ligne-actif").querySelector("[data-grille-ligne]")!;
    expect(colonnes(grille.className).at(-1)).toBe("6rem");
  });

  it("rien de saisi : pas de « 0 € » en tête, la case du total reste en place", () => {
    render(<BlocActifs montants={[null]} />);
    const total = screen.getByTestId("entete-bloc").querySelector("[data-total-bloc]")!.firstElementChild!;
    expect(total.children).toHaveLength(2);
    expect(total.firstElementChild!.textContent).toBe("");
  });
});

describe("tous les blocs d'actifs passent par le total partagé", () => {
  it.each([
    ["components/crm/BlocPlacements.tsx", "Disponibilités, supports financiers, épargne retraite, placements alternatifs"],
    ["pages/FicheClient.tsx", "Patrimoine immobilier, Titres de sociétés"],
  ])("%s (%s)", (chemin) => {
    const code = source(chemin);
    expect(code).toContain("TotalEtAjoutDuBloc");
    // Plus de total écrit à la main devant un « Ajouter » : il ne tomberait pas sur la colonne.
    expect(code).not.toMatch(/\{euros\(total(?:Immo|Societes)?\)\}/);
    // Les cartes d'actifs gardent les marges de la carte, en tête comme au corps.
    expect(code).not.toMatch(/<Card(?:Header|Content) className="[^"]*\b(?:px|pl|pr)-/);
  });

  it("la fiche : l'immobilier et les titres de sociétés utilisent le total partagé", () => {
    const fiche = source("pages/FicheClient.tsx");
    const immobilier = fiche.split("{/* Immobilier */}")[1]?.split("{/* LES QUATRE BLOCS FINANCIERS")[0] ?? "";
    expect(immobilier).toContain("<TotalEtAjout ");
    const titres = fiche.split("{/* LES TITRES DE SOCIÉTÉS")[1]?.split("<LignesTitresAttribues")[0] ?? "";
    expect(titres).toContain("<TotalEtAjoutDuBloc");
  });
});

/* ── Les crédits ── */

const REFERENTIEL = {
  parametres: {
    endettement: {
      seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5,
      taux_reference_20_ans_pct: 3.5, taux_reference_25_ans_pct: 4,
    },
  },
  credits: {
    types: [
      { code: "immo_rp", libelle: "Immobilier - résidence principale", immobilier: true },
      { code: "consommation", libelle: "Crédit à la consommation", immobilier: false },
      { code: "auto", libelle: "Crédit auto", immobilier: false },
    ],
    natures: [{ code: "amortissable", libelle: "Amortissable" }],
    garanties: [{ code: "aucune", libelle: "Aucune" }],
  },
} as unknown as ReferentielBilan;

/** Un crédit saisi à trois champs, daté du jour : rien ne se vieillit. */
const credit = (id: string, crd: string, mensualite: string, extra: Partial<Credit> = {}): Credit => ({
  id, type: "consommation", libelle: `Prêt ${id}`, titulaire: "foyer", bien_id: null,
  capital_restant_du: crd, mensualite, date_valorisation: jourDeParis(),
  capital_initial: "", duree_mois: "", date_deblocage: "", taux_nominal_pct: "", ...extra,
});

function afficherCredits(credits: Credit[]) {
  return render(
    <BlocCredits
      credits={credits} biens={[]}
      personnes={[{ cle: "personne1", libelle: "Bernard" }, { cle: "personne2", libelle: "Wilfrid" }]}
      referentiel={REFERENTIEL} revenus={{ netRecurrent: 120000, netLocatif: 0 }} onChange={vi.fn()}
    />,
  );
}

const cellulesDe = (racine: HTMLElement) => {
  const zone = racine.querySelector("[data-grille-ligne], [data-grille-totaux]")!.firstElementChild as HTMLElement;
  return { zone, montant: zone.children[1] as HTMLElement, secondaire: zone.children[2] as HTMLElement };
};

describe("capital restant dû et mensualité chacun à la verticale de son total", () => {
  it("les totaux reposent sur la grille des lignes : mêmes colonnes, mêmes cellules", () => {
    afficherCredits([credit("a", "345 000", "1 500"), credit("b", "225 000", "900"), credit("c", "150 000", "650")]);
    const totaux = screen.getByTestId("totaux-emprunt");
    const t = cellulesDe(totaux);
    for (const c of ENCART_LIGNE.split(" ")) expect(classes(totaux)).toContain(c);
    expect(totaux.querySelector("[data-grille-totaux]")!.className).toBe(CLASSES_LIGNE_RESUME.credits.grille);
    expect(t.zone.className).toBe(CLASSES_LIGNE_RESUME.credits.zone);
    expect(t.montant.className).toBe(CELLULE_MONTANT);
    expect(t.secondaire.className).toBe(CLASSES_LIGNE_RESUME.credits.secondaire);
    for (const ligne of screen.getAllByTestId("ligne-credit")) {
      const l = cellulesDe(ligne);
      for (const c of ENCART_LIGNE.split(" ")) expect(classes(ligne)).toContain(c);
      expect(ligne.querySelector("[data-grille-ligne]")!.className).toBe(CLASSES_LIGNE_RESUME.credits.grille);
      expect(l.zone.className).toContain(CLASSES_LIGNE_RESUME.credits.zone);
      expect(l.montant.className).toBe(CELLULE_MONTANT);
      expect(l.secondaire.className).toBe(CLASSES_LIGNE_RESUME.credits.secondaire);
    }
  });

  it("en ligne : la mensualité en dernière colonne fixe, le restant dû à largeur de contenu juste avant", () => {
    const zone = CLASSES_LIGNE_RESUME.credits.zone;
    expect(zone).toContain("[@container(min-width:36rem)]:grid-cols-[minmax(0,1fr)_auto_9rem]");
    expect(colonnes(CLASSES_LIGNE_RESUME.credits.grille)).toEqual(["minmax(0,1fr)", "6rem"]);
    // La mensualité, un montant comme le restant dû : à droite, en gras, 16 px.
    expect(CLASSES_LIGNE_RESUME.credits.secondaire.split(" "))
      .toEqual(expect.arrayContaining(["text-right", "text-base", "font-semibold", "tabular-nums", "whitespace-nowrap"]));
    expect(CLASSES_LIGNE_RESUME.credits.secondaire).not.toMatch(/text-left|text-muted-foreground|text-xs/);
  });

  it("l'addition se lit : 345 000 + 225 000 + 150 000 = 720 000 € ; 1 500 + 900 + 650 = 3 050 €/mois", () => {
    afficherCredits([credit("a", "345 000", "1 500"), credit("b", "225 000", "900"), credit("c", "150 000", "650")]);
    const t = cellulesDe(screen.getByTestId("totaux-emprunt"));
    expect(t.montant).toHaveTextContent("Passif total");
    expect(sansEspaces(t.montant.lastElementChild!.textContent)).toBe("720 000 €");
    expect(t.secondaire).toHaveTextContent("Total des mensualités");
    expect(sansEspaces(t.secondaire.lastElementChild!.textContent)).toBe("3 050 €/mois");
    expect(screen.getAllByTestId("credit-restant-du").map((e) => sansEspaces(e.textContent)))
      .toEqual(["345 000 €", "225 000 €", "150 000 €"]);
    // L'unité écrite pareil sur les lignes et le total : les chiffres tombent l'un sous l'autre.
    expect(screen.getAllByTestId("credit-par-mois").map((e) => sansEspaces(e.textContent)))
      .toEqual(["1 500 €/mois", "900 €/mois", "650 €/mois"]);
  });

  it("deux lignes : un capital à 8 chiffres, un capital vide", () => {
    afficherCredits([credit("a", "12 345 678", "45 000"), credit("b", "", "200")]);
    const t = cellulesDe(screen.getByTestId("totaux-emprunt"));
    expect(sansEspaces(t.montant.lastElementChild!.textContent)).toBe("12 345 678 €");
    expect(sansEspaces(t.secondaire.lastElementChild!.textContent)).toBe("45 200 €/mois");
    expect(screen.getAllByTestId("credit-restant-du").map((e) => sansEspaces(e.textContent)))
      .toEqual(["12 345 678 €", "-"]);
  });

  /* Un crédit à venir n'est ni au
     passif ni dans le total des mensualités ; sa colonne le dit par un tiret,
     comme l'imprimé, et sa mensualité future passe en sous-ligne, au format du
     différé. La colonne s'additionne : 500 + - = 500 €/mois. */
  it("un crédit à venir, tiret dans ses deux colonnes, la mensualité future en sous-ligne", () => {
    afficherCredits([
      credit("a", "10 000", "500", { date_deblocage: "2024-01-01" }),
      credit("b", "", "300", { capital_initial: "15000", date_deblocage: "2099-03-01" }),
    ]);
    const t = cellulesDe(screen.getByTestId("totaux-emprunt"));
    expect(screen.getAllByTestId("credit-restant-du").map((e) => sansEspaces(e.textContent)))
      .toEqual(["10 000 €", "-"]);
    expect(screen.getAllByTestId("credit-par-mois").map((e) => sansEspaces(e.textContent)))
      .toEqual(["500 €/mois", "-"]);
    expect(sansEspaces(t.montant.lastElementChild!.textContent)).toBe("10 000 €");
    expect(sansEspaces(t.secondaire.lastElementChild!.textContent)).toBe("500 €/mois");
    expect(sansEspaces(screen.getByTestId("credit-a-venir").textContent))
      .toBe("à venir : 300 €/mois à partir du 01/03/2099");
    // La ligne garde la grille partagée : l'alignement des crédits tient.
    const [, aVenir] = screen.getAllByTestId("ligne-credit");
    expect(aVenir.querySelector("[data-grille-ligne]")!.className).toBe(CLASSES_LIGNE_RESUME.credits.grille);
    expect(cellulesDe(aVenir).secondaire.className).toBe(CLASSES_LIGNE_RESUME.credits.secondaire);
  });

  it("un crédit à venir en différé total ne dit pas « 0 €/mois »", () => {
    afficherCredits([credit("d", "", "", {
      capital_initial: "200000", taux_nominal_pct: "3", duree_mois: "360", date_deblocage: "2099-01-01",
      nature: "differe_total", differe_mois: "12",
    })]);
    expect(sansEspaces(screen.getByTestId("credit-a-venir").textContent)).not.toMatch(/ 0 €\/mois/);
    expect(sansEspaces(screen.getByTestId("credit-par-mois").textContent)).toBe("-");
  });

  it("un crédit à venir sans mensualité garde sa date de déblocage", () => {
    afficherCredits([credit("b", "", "", { capital_initial: "15000", date_deblocage: "2099-03-01" })]);
    expect(sansEspaces(screen.getByTestId("credit-a-venir").textContent)).toBe("à venir (déblocage le 01/03/2099)");
    expect(sansEspaces(screen.getByTestId("credit-par-mois").textContent)).toBe("-");
  });

  it("aucun crédit : les totaux à 0 € gardent leur place, la liste dit quoi faire", () => {
    afficherCredits([]);
    const t = cellulesDe(screen.getByTestId("totaux-emprunt"));
    expect(sansEspaces(t.montant.lastElementChild!.textContent)).toBe("0 €");
    expect(screen.getByText(/Aucun crédit/)).toBeInTheDocument();
  });

  it("la corbeille d'un crédit dans la colonne fixe, sous « Ajouter »", () => {
    afficherCredits([credit("a", "1 000", "100")]);
    const ajout = screen.getByRole("button", { name: "Ajouter à Charges d'emprunt" });
    const caseAjouter = ajout.closest("[data-total-bloc] > div > div") as HTMLElement;
    expect(classes(caseAjouter)).toContain("justify-end");
    expect(colonnes((caseAjouter.parentElement as HTMLElement).className).at(-1)).toBe("6rem");
    const actions = screen.getByTestId("ligne-credit").querySelector("[data-grille-ligne]")!.lastElementChild as HTMLElement;
    expect(classes(actions)).toContain("justify-end");
    expect(within(actions).getByRole("button", { name: "Supprimer le crédit Prêt a" })).toBeInTheDocument();
  });
});

describe("plus d'encart « Mensualités qui se libèrent »", () => {
  it("même avec des crédits qui ont une date de fin", () => {
    const avecFin = credit("a", "9 000", "300", { capital_initial: "15000", duree_mois: "48", date_deblocage: "2025-03-01", taux_nominal_pct: "4" });
    // Le calcul sert toujours une étape : seul l'écran la tait.
    expect(syntheseCredits([avecFin], REFERENTIEL.parametres as ParametresBilan, { netRecurrent: 120000, netLocatif: 0 }).echeancier).toHaveLength(1);
    afficherCredits([avecFin]);
    expect(screen.queryByText(/se libèrent/)).toBeNull();
    expect(screen.queryByTestId("mensualites-liberees")).toBeNull();
    // La date de fin reste sur la ligne.
    expect(within(screen.getByTestId("ligne-credit")).getByText(/fin 03\/2029/)).toBeInTheDocument();
  });
});

describe("l'en-tête de la colonne dit « Mensualités »", () => {
  it("« Restant dû » puis « Mensualités », plus « Par mois »", () => {
    afficherCredits([credit("a", "1 000", "100")]);
    expect(screen.getByTestId("entete-credits").textContent).toBe("Restant dûMensualités");
    expect(source("components/crm/BlocCredits.tsx")).not.toContain('"Par mois"');
  });
});
