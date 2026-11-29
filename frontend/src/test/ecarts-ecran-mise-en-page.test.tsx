/**
 * Les écarts d'écran relevés à la relecture de conformité. jsdom ne mesure
 * rien : ces gardes tiennent la structure qui a été mesurée dans Chromium
 * (Playwright), pour qu'un retour en arrière se voie.
 *
 * Roster fictif fermé : Paul et Marie Lefort, leur fils Wilfrid.
 */
import { cloneElement, type ReactElement } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("recharts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("recharts")>()),
  ResponsiveContainer: ({ children }: { children: ReactElement }) => cloneElement(children, { width: 160, height: 160 }),
}));

import { SynthesePatrimoine } from "@/components/crm/SynthesePatrimoine";
import { CLASSES_LIGNE_RESUME, CONTENEUR_REQUETE, LigneResume, TotauxLignesResume, EnTeteLignesResume } from "@/components/crm/LigneResume";
import { MoyensInvestissement } from "@/components/crm/MoyensInvestissement";
import { BlocRetraite, GRILLE_RETRAITE, LigneRetraite } from "@/components/crm/BlocRetraite";
import { DetailBien, type DetailDuBien } from "@/components/crm/DetailBien";
import { EscalierBareme, noteSeuilsPlafonnes } from "@/components/crm/EscalierBareme";
import { LignesTitresAttribues, titreVierge } from "@/components/crm/LignesTitresAttribues";
import { detenteursDepuisLEtiquette, lignesRemplies, memeQueLeDepart } from "@/lib/detenteurs-bien";
import { dejaEnPlaceSousLaCase, mentionVersementsEnPlace } from "@/lib/versements-en-place";
import { repartitionParPersonne } from "@/lib/repartition-par-personne";
import type { TrancheBaremeIR } from "@/lib/bilan-revenus";

const espaces = (texte: string | null) => (texte ?? "").replace(/[\u202f\xa0]/g, " ");
const classes = (el: Element | null) => (el?.className ?? "").split(/\s+/).filter(Boolean);

const PARTS = [
  { code: "immobilier", nom: "Immobilier", valeur: 1_260_000 },
  { code: "investie", nom: "Supports financiers", valeur: 262_000 },
  { code: "comptes", nom: "Disponibilités bancaires", valeur: 72_950 },
];
const PAR_DETENTEUR = repartitionParPersonne(
  [{ cle: "a", libelle: "Paul", toujours: true }, { cle: "b", libelle: "Marie", toujours: true }],
  [{ cle: "a", montant: 900_000 }, { cle: "b", montant: 694_950 }],
);

describe("la légende garde ses libellés dans la moitié gauche", () => {
  it("avec les barres : la gauche s'empile, le partage suit la carte (requête de conteneur), pas l'écran", () => {
    render(<SynthesePatrimoine parts={PARTS} valeurNette={1_594_950} passif={0} parDetenteur={PAR_DETENTEUR} />);
    const conteneur = screen.getByTestId("synthese-conteneur");
    // Le conteneur est un enveloppant nu, la grille est son enfant.
    expect(classes(conteneur)).toEqual(["[container-type:inline-size]"]);
    const moities = screen.getByTestId("synthese-moities");
    expect(moities.parentElement).toBe(conteneur);
    expect(moities.className).toContain("[@container(min-width:40rem)]:grid-cols-[minmax(0,auto)_minmax(18rem,1fr)]");
    // Plus de paliers d'écran dans la moitié gauche : c'est eux qui écrasaient les noms à 0 px.
    const gauche = screen.getByTestId("synthese-gauche");
    expect(gauche.innerHTML).not.toMatch(/(md|lg|min-\[1400px\]):grid-cols/);
    // L'anneau et sa légende côte à côte, la légende dessous s'ils ne tiennent pas.
    const legende = within(gauche).getByTestId("legende-patrimoine");
    expect(classes(legende.parentElement)).toEqual(expect.arrayContaining(["flex", "flex-wrap"]));
    expect(within(legende).getAllByRole("listitem").map((li) => li.children[1].textContent))
      .toEqual(["Immobilier", "Supports financiers", "Disponibilités bancaires"]);
    // Le trait vertical suit le même palier que le partage.
    expect(screen.getByTestId("synthese-droite").className).toContain("[@container(min-width:40rem)]:border-l");
    expect(within(screen.getByTestId("synthese-droite")).getByTestId("repartition-par-detenteur")).toBeInTheDocument();
  });

  it("personne seule, sans barres : la mise en page d'avant, inchangée", () => {
    const { container } = render(<SynthesePatrimoine parts={PARTS} valeurNette={1_594_950} passif={0} />);
    expect(screen.queryByTestId("synthese-conteneur")).toBeNull();
    expect(container.querySelector(".marque-card > div > div")?.className)
      .toBe("grid grid-cols-[minmax(0,1fr)] items-center gap-6 md:grid-cols-[10rem_minmax(0,1fr)] min-[1400px]:grid-cols-[max-content_10rem_minmax(0,1fr)]");
  });
});

/* Structure gardée ; la vraie cause de la ligne vide est le `fieldset` de la
   fiche. */
describe("le conteneur de requête d'une ligne est un enveloppant nu, jamais la grille", () => {
  it("ligne, totaux et en-tête : encart dehors, conteneur nu, grille dedans", () => {
    render(
      <>
        <EnTeteLignesResume variante="credits" montant="Restant dû" secondaire="Mensualités" testId="entete" />
        <TotauxLignesResume variante="credits" montant="281 039 €" secondaire="2 091 €" testId="totaux" />
        <LigneResume variante="actifs" titre="Maison familiale" montant="600 000 €" testId="ligne" surOuvrir={() => {}} />
      </>,
    );
    const cas = [
      [screen.getByTestId("ligne"), "[data-grille-ligne]"],
      [screen.getByTestId("totaux"), "[data-grille-totaux]"],
      [screen.getByTestId("entete"), "[data-grille-entete]"],
    ] as const;
    for (const [exterieur, selecteur] of cas) {
      expect(exterieur.className).not.toContain("container-type");
      const grille = exterieur.querySelector(selecteur)!;
      expect(grille.className).not.toContain("container-type");
      const conteneur = grille.closest(`[class="${CONTENEUR_REQUETE}"]`);
      expect(conteneur).not.toBeNull();
      expect(exterieur.contains(conteneur)).toBe(true);
    }
    // La ligne : le conteneur est l'enfant direct de l'encart, la grille le sien.
    const ligne = screen.getByTestId("ligne");
    expect(ligne.firstElementChild?.className).toBe(CONTENEUR_REQUETE);
    expect(ligne.firstElementChild?.firstElementChild?.hasAttribute("data-grille-ligne")).toBe(true);
  });
});

describe("titre, sous-ligne et complément passent à la ligne", () => {
  it("à toutes les largeurs (plus seulement sous 22rem), les textes tronqués de la colonne du nom reprennent le retour à la ligne", () => {
    for (const variante of ["actifs", "credits", "revenus"] as const) {
      expect(CLASSES_LIGNE_RESUME[variante].nom).toContain(" [&_.truncate]:whitespace-normal");
      expect(CLASSES_LIGNE_RESUME[variante].nom).not.toContain("[@container(max-width:22rem)]:[&_.truncate]");
    }
    render(
      <LigneResume
        variante="actifs" titre="Résidence secondaire au bord du lac" sousLigne="Résidence principale · Paul et Marie"
        complement={<p><span className="truncate">Crédit · reste 207 439 €</span></p>} montant="600 000 €" testId="ligne"
      />,
    );
    const nom = screen.getByTestId("ligne").querySelector("[data-grille-ligne]")!.firstElementChild!.firstElementChild!;
    expect(nom.className).toContain("[&_.truncate]:break-words");
    expect(nom.querySelectorAll(".truncate")).toHaveLength(3);
  });
});

describe("Moyens d'investissement, une ligne par personne au téléphone, « dont » sous la case", () => {
  const monter = (dejaEnPlace = {}) => render(
    <MoyensInvestissement
      fiche={{ effortEpargneMensuelPersonne1: "500", effortEpargneMensuelPersonne2: "300", epargneDisponibleInvestirPersonne1: "50000" }}
      poser={() => {}} patrimoineFinancier={389_950}
      personnes={[{ position: "personne1", libelle: "Paul" }, { position: "personne2", libelle: "Marie" }]}
      dejaEnPlace={dejaEnPlace}
    />,
  );

  it("sous sm, une colonne : chaque case sur sa ligne, le prénom à gauche, la case sur le reste", () => {
    monter();
    const groupe = screen.getByRole("group", { name: "Capacité d'épargne mensuelle" });
    expect(classes(groupe)).toEqual(expect.arrayContaining(["grid-cols-1", "sm:grid-cols-[minmax(0,1fr)_repeat(3,9rem)]"]));
    const champ = within(groupe).getByLabelText("Capacité d'épargne mensuelle - Paul");
    const cellule = champ.closest(".sm\\:block")!;
    expect(classes(cellule)).toEqual(expect.arrayContaining(["grid", "grid-cols-[6rem_minmax(0,1fr)]", "sm:block"]));
    expect(cellule.firstElementChild).toHaveTextContent("Paul");
    expect(classes(cellule.firstElementChild)).toContain("sm:hidden");
    expect(within(groupe).getByTestId("total-foyer").firstElementChild).toHaveTextContent("Total foyer");
  });

  it("« dont 200 €/mois déjà en place » sous la case de Paul, le détail en infobulle", () => {
    monter({ personne1: { texte: "dont 200 €/mois déjà en place", detail: "PER individuel" } });
    const mention = screen.getByTestId("deja-en-place");
    expect(mention).toHaveTextContent("dont 200 €/mois déjà en place");
    expect(mention).toHaveAttribute("title", "PER individuel");
    const casePeter = screen.getByLabelText("Capacité d'épargne mensuelle - Paul").closest(".sm\\:block")!;
    expect(casePeter.contains(mention)).toBe(true);
    // Pas sous l'enveloppe confiée.
    expect(within(screen.getByRole("group", { name: "Enveloppe confiée" })).queryByTestId("deja-en-place")).toBeNull();
  });

  it("personne seule : la mention sous sa case unique", () => {
    render(
      <MoyensInvestissement
        fiche={{ effortEpargneMensuel: "400" }} poser={() => {}} patrimoineFinancier={0}
        personnes={[{ position: "personne1", libelle: "Paul" }]}
        dejaEnPlace={{ personne1: { texte: "dont 50 €/mois déjà en place", detail: "Assurance-vie" } }}
      />,
    );
    const groupe = screen.getByRole("group", { name: "Capacité d'épargne mensuelle" });
    expect(within(groupe).getByTestId("deja-en-place")).toHaveTextContent("dont 50 €/mois déjà en place");
  });

  it("le texte : total au centime s'il le faut, les lignes somment le total", () => {
    expect(dejaEnPlaceSousLaCase([])).toBeNull();
    const deux = dejaEnPlaceSousLaCase([{ libelle: "PER Assureur Exemple", montant: 200 }, { libelle: "Assurance-vie", montant: 50 }])!;
    expect(espaces(deux.texte)).toBe("dont 250 €/mois déjà en place");
    expect(espaces(deux.detail)).toBe("PER Assureur Exemple 200 €, Assurance-vie 50 €");
    const centimes = dejaEnPlaceSousLaCase([{ libelle: "A", montant: 33.33 }, { libelle: "B", montant: 33.33 }, { libelle: "C", montant: 33.34 }])!;
    expect(espaces(centimes.texte)).toBe("dont 100,00 €/mois déjà en place");
    // La mention longue d'avant, inchangée pour les lignes restantes (commun, enfants).
    expect(espaces(mentionVersementsEnPlace([{ libelle: "Assurance-vie", montant: 50 }]))).toBe("50 €/mois déjà en place (Assurance-vie)");
    expect(espaces(dejaEnPlaceSousLaCase([{ libelle: "Gros", montant: 12_345_678 }])!.texte)).toBe("dont 12 345 678 €/mois déjà en place");
  });
});

describe("au téléphone, le prénom sur sa ligne", () => {
  it("sous sm, deux colonnes (âge, pension) et le prénom sur toute la ligne", () => {
    expect(GRILLE_RETRAITE).toMatch(/^grid grid-cols-\[5rem_minmax\(0,1fr\)\] sm:grid-cols-\[minmax\(0,10rem\)_6rem_12rem_minmax\(0,1fr\)\]/);
    render(
      <BlocRetraite>
        <LigneRetraite libelle="Paul" ageDepart="64" pension="" surModifier={() => {}} />
      </BlocRetraite>,
    );
    const prenom = within(screen.getByTestId("retraite-de-la-personne")).getByText("Paul");
    expect(classes(prenom)).toEqual(expect.arrayContaining(["col-span-2", "sm:col-span-1"]));
    // L'en-tête n'a pas de case de prénom sous sm : « Âge de départ » tombe au-dessus de l'âge.
    const entete = screen.getByTestId("entete-retraite");
    expect(classes(entete.children[0])).toEqual(["hidden", "sm:block"]);
    expect(entete.children[1]).toHaveTextContent("Âge de départ");
  });
});

describe("« Ajouter un détenteur » du bien", () => {
  const CHOIX = [
    { cle: "personne1", libelle: "Paul" },
    { cle: "personne2", libelle: "Marie" },
    { cle: "enfant:w1", libelle: "Wilfrid" },
  ];
  const afficher = (bien: DetailDuBien, depart: DetailDuBien["detenteurs"] = []) => {
    const surDetenteurs = vi.fn();
    const rendu = render(
      <DetailBien bien={bien} choixDetenteurs={CHOIX} surMaj={() => {}} surDetenteurs={surDetenteurs} detenteursDeDepart={depart} />,
    );
    return { surDetenteurs, ...rendu };
  };

  it("au premier clic, l'étiquette retenue devient la première ligne à 100 %, la ligne ajoutée dessous", () => {
    const { surDetenteurs } = afficher({ modeDetention: "pleine_propriete" }, [{ ref: "personne1", nom: "Paul", part: "100" }]);
    fireEvent.click(screen.getByText("Ajouter un détenteur"));
    expect(surDetenteurs).toHaveBeenCalledWith([
      { ref: "personne1", nom: "Paul", part: "100" }, { nom: "", part: "", ref: "" },
    ]);
  });

  it("une liste déjà là : le clic ajoute une ligne, sans reprendre l'étiquette", () => {
    const { surDetenteurs } = afficher(
      { modeDetention: "indivision", detenteurs: [{ ref: "personne2", nom: "Marie", part: "100" }] },
      [{ ref: "personne1", nom: "Paul", part: "100" }],
    );
    fireEvent.click(screen.getByText("Ajouter un détenteur"));
    expect(surDetenteurs).toHaveBeenCalledWith([{ ref: "personne2", nom: "Marie", part: "100" }, { nom: "", part: "", ref: "" }]);
  });

  it("l'alerte des parts attend une saisie ; une liste enregistrée la montre dès l'ouverture", () => {
    const vide = { modeDetention: "indivision", detenteurs: [{ nom: "", part: "", ref: "" }] };
    const { rerender, unmount } = afficher({ modeDetention: "indivision" });
    // La liste naît vide (aucune étiquette retenue) : pas d'alerte « 0 % ».
    rerender(<DetailBien bien={vide} choixDetenteurs={CHOIX} surMaj={() => {}} surDetenteurs={() => {}} />);
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(screen.getByLabelText("Part du détenteur 1"), { target: { value: "60" } });
    rerender(<DetailBien bien={{ ...vide, detenteurs: [{ nom: "", part: "60", ref: "" }] }} choixDetenteurs={CHOIX} surMaj={() => {}} surDetenteurs={() => {}} />);
    expect(screen.getByRole("alert")).toHaveTextContent(/60\s?%/);
    unmount();
    afficher({ modeDetention: "indivision", detenteurs: [{ ref: "personne1", nom: "Paul", part: "60" }, { ref: "personne2", nom: "Marie", part: "30" }] });
    expect(screen.getByRole("alert")).toHaveTextContent(/90\s?%/);
  });

  it("un seul « Détenteur » : le libellé du champ, pas d'en-tête de colonne redit", () => {
    afficher({ modeDetention: "indivision", detenteurs: [{ ref: "personne1", nom: "Paul", part: "100" }] }, []);
    const liste = screen.getByTestId("liste-detenteurs");
    expect(within(liste).queryByText("Détenteur")).toBeNull();
    expect(within(liste).getByText("Part")).toBeInTheDocument();
    expect(screen.getAllByText("Détenteur")).toHaveLength(1);
  });

  it("les enfants sont proposés dans le menu de la liste", () => {
    afficher({ modeDetention: "indivision", detenteurs: [{ nom: "", part: "", ref: "" }] });
    fireEvent.keyDown(screen.getByLabelText("Détenteur 1"), { key: "ArrowDown" });
    expect(screen.getByRole("option", { name: "Wilfrid" })).toBeInTheDocument();
  });

  it("l'étiquette en lignes : une personne à 100 %, le commun à deux 50/50, un enfant, rien", () => {
    const personnes = [{ cle: "personne1", libelle: "Paul" }, { cle: "personne2", libelle: "Marie" }];
    const libelleEnfant = () => "Wilfrid";
    expect(detenteursDepuisLEtiquette({ cible: "personne2", personnes, libelleEnfant }))
      .toEqual([{ ref: "personne2", nom: "Marie", part: "100" }]);
    expect(detenteursDepuisLEtiquette({ cible: "Commun", personnes, libelleEnfant })).toEqual([
      { ref: "personne1", nom: "Paul", part: "50" }, { ref: "personne2", nom: "Marie", part: "50" },
    ]);
    expect(detenteursDepuisLEtiquette({ cible: "enfant:w1", personnes, libelleEnfant }))
      .toEqual([{ ref: "enfant:w1", nom: "Wilfrid", part: "100" }]);
    expect(detenteursDepuisLEtiquette({ cible: null, personnes, libelleEnfant })).toEqual([]);
    // Personne seule mariée, « Commun » : pas de seconde personne à nommer, pas de ligne inventée.
    expect(detenteursDepuisLEtiquette({ cible: "Commun", personnes: personnes.slice(0, 1), libelleEnfant })).toEqual([]);
    // Une personne qui n'est plus au foyer : rien.
    expect(detenteursDepuisLEtiquette({ cible: "personne:x", personnes, libelleEnfant })).toEqual([]);
  });

  it("la ligne ajoutée retirée, une liste égale à l'étiquette s'efface ; un retrait réarme l'alerte", () => {
    const depart = [{ ref: "personne1", nom: "Paul", part: "50" }, { ref: "personne2", nom: "Marie", part: "50" }];
    const { surDetenteurs, unmount } = afficher({ modeDetention: "indivision", detenteurs: [...depart, { nom: "", part: "", ref: "" }] }, depart);
    fireEvent.click(screen.getByRole("button", { name: "Retirer le détenteur 3" }));
    expect(surDetenteurs).toHaveBeenLastCalledWith([]);
    fireEvent.click(screen.getByRole("button", { name: "Retirer le détenteur 2" }));
    expect(surDetenteurs).toHaveBeenLastCalledWith([...depart.slice(0, 1), { nom: "", part: "", ref: "" }]);
    unmount();
    // Partie d'une liste vide sans part saisie, « Paul 50 % » seul après un retrait : l'alerte.
    const rendu = render(
      <DetailBien
        bien={{ modeDetention: "indivision", detenteurs: [{ ref: "personne1", nom: "Paul", part: "50" }] }}
        choixDetenteurs={CHOIX} surMaj={() => {}} surDetenteurs={() => {}} detenteursDeDepart={depart}
      />,
    );
    expect(within(rendu.container).getByRole("alert")).toHaveTextContent(/50\s?%/);
    expect(memeQueLeDepart([{ ...depart[0], part: "60" }, depart[1]], depart)).toBe(false);
    expect(memeQueLeDepart([...depart, { nom: "", part: "" }], depart)).toBe(true);
    expect(memeQueLeDepart([], [])).toBe(false);
  });

  it("la ligne posée vide ne compte pas dans la lecture de la liste", () => {
    expect(lignesRemplies([{ ref: "personne1", nom: "Paul", part: "100" }, { nom: "", part: "", ref: "" }]))
      .toEqual([{ ref: "personne1", nom: "Paul", part: "100" }]);
    expect(lignesRemplies([{ nom: "  ", part: " " }])).toEqual([]);
    expect(lignesRemplies([{ nom: "", part: "20", ref: "" }])).toHaveLength(1);
  });
});

describe("l'escalier dit pourquoi ses seuils sont à 2 parts quand le quotient est plafonné", () => {
  const TRANCHES: TrancheBaremeIR[] = [
    { jusqu_a_euros: 11_600, taux_pct: 0 }, { jusqu_a_euros: 29_579, taux_pct: 11 },
    { jusqu_a_euros: 84_577, taux_pct: 30 }, { jusqu_a_euros: 181_917, taux_pct: 41 },
    { jusqu_a_euros: null, taux_pct: 45 },
  ];

  it("plafonné (106 500 €, 3 parts, plafond 1 807 €) : une infobulle dans l'en-tête, rien sous le graphique", () => {
    render(
      <EscalierBareme
        revenuImposable={106_500} parts={3} tranches={TRANCHES} tmiSaisie={null} annee={2026}
        plafonnement={{ partsDeBase: 2, plafond: 1807 }}
      />,
    );
    const note = "Quotient familial plafonné : les seuils de passage suivent 2 parts (parts de base), pas les 3 parts du foyer.";
    expect(screen.getByTestId("seuils-plafonnes")).toHaveAttribute("aria-label", note);
    // Pas de phrase sous l'escalier.
    expect(screen.getByTestId("escalier-bareme")).not.toHaveTextContent(/barème ×|Seuils de passage/);
    // Les seuils dorés à 2 parts : 11 600 x 2.
    expect(espaces(screen.getByTestId("seuil-0").textContent)).toBe("23 200 €");
  });

  it("non plafonné : pas d'infobulle", () => {
    render(<EscalierBareme revenuImposable={40_000} parts={1} tranches={TRANCHES} tmiSaisie={null} annee={2026} plafonnement={{ partsDeBase: 1, plafond: 1807 }} />);
    expect(screen.queryByTestId("seuils-plafonnes")).toBeNull();
    expect(noteSeuilsPlafonnes(2, 2)).toBeNull();
    expect(noteSeuilsPlafonnes(1, 0)).toBeNull();
    expect(noteSeuilsPlafonnes(2, 2.5)).toBe("Quotient familial plafonné : les seuils de passage suivent 2 parts (parts de base), pas les 2,5 parts du foyer.");
  });
});

describe("un titre neuf, dans sa fenêtre, n'a pas encore de ligne derrière", () => {
  it("pas de « Type à choisir » sous la fenêtre ouverte ; les autres titres restent", () => {
    const existant = { ...titreVierge("personne1"), id: "t1", type: "AGA" as const, societe: "Berkshire", valeur: "10000" };
    const neuf = { ...titreVierge("personne1"), id: "t2" };
    render(
      <LignesTitresAttribues
        titres={[existant, neuf]} societesPropres={null} onChange={() => {}}
        ouvert={{ id: "t2", neuf: true }} surOuvrir={() => {}} surFermer={() => {}}
      />,
    );
    const lignes = screen.getAllByTestId("ligne-actif");
    expect(lignes).toHaveLength(1);
    expect(lignes[0]).toHaveTextContent("AGA");
    expect(screen.queryByText("Type à choisir")).toBeNull();
  });
});
