/**
 * Les fenêtres de saisie (actif, bien, crédit, revenu) : gardes de design.
 *
 * - pied collant, seul le corps défile, la fenêtre tient dans 90 % de
 *   la hauteur (1280x800 compris).
 * - l'unité dans la case, jamais « (€) » au libellé.
 * - Désignation, Valorisation, Détenteur.
 * - « + Ajouter un détenteur » sous les étiquettes du détenteur.
 * - un seul style de sous-ajout.
 * - un menu vide est vide, sans « - » ni texte.
 */
import { readFileSync } from "node:fs";
import { useState, type ReactNode } from "react";
import { resolve } from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { resteASaisir } from "@/components/commun/GabaritFenetre";
import { BlocPlacements, type LignePlacement } from "@/components/crm/BlocPlacements";
import { CreditDuBien } from "@/components/crm/CreditDuBien";
import { DetailBien } from "@/components/crm/DetailBien";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import type { Credit } from "@/lib/bilan-credits";

const source = (chemin: string) => readFileSync(resolve(__dirname, "..", chemin), "utf8");
/** Le texte où chercher : le fichier entier, ou, pour la fiche (pas à cette zone), la fenêtre du bien seule. */
function libellesDe(fichier: string): string {
  const texte = source(fichier);
  if (!fichier.endsWith("FicheClient.tsx")) return texte;
  const debut = texte.indexOf("champsDuBien={(detenteur)");
  const fin = texte.indexOf("sectionCredit={(", debut);
  // Un repère renommé ne doit pas rendre la garde vide, donc verte.
  expect(debut).toBeGreaterThan(0);
  expect(fin).toBeGreaterThan(debut);
  return texte.slice(debut, fin);
}
const FENETRES = [
  "components/crm/patrimoine/FenetreActif.tsx", "components/crm/DetailBien.tsx", "components/crm/CreditDuBien.tsx",
  "components/crm/FenetreCredit.tsx", "components/crm/revenus/FenetreRevenu.tsx", "components/crm/BlocPlacements.tsx",
  "components/crm/LignesTitresAttribues.tsx",
];

describe("le pied de la fenêtre d'un actif reste visible", () => {
  it("le corps défile seul, Enregistrer et Annuler sont hors du corps, la fenêtre tient dans 90 % de la hauteur", () => {
    render(
      <FenetreActif titre="Patrimoine immobilier : T2 Tours" idLigne="bien-0" neuf lectureSeule={false} surFermer={vi.fn()}
        manquants={{ type: false, montant: true }}
      >
        <div style={{ height: 2000 }}>Contenu long</div>
      </FenetreActif>,
    );
    const fenetre = screen.getByRole("dialog");
    const corps = within(fenetre).getByTestId("corps-fenetre");
    const pied = within(fenetre).getByTestId("pied-fenetre");
    expect(fenetre.className).toMatch(/max-h-\[90vh\]/);
    expect(fenetre.className).toMatch(/(^|\s)overflow-hidden(\s|$)/);
    expect(fenetre.className).not.toMatch(/(^|\s)overflow-y-auto(\s|$)/);
    expect(corps.className).toMatch(/(^|\s)overflow-y-auto(\s|$)/);
    expect(corps).toHaveTextContent("Contenu long");
    for (const nom of ["Enregistrer", "Annuler"]) {
      const bouton = within(pied).getByRole("button", { name: nom });
      expect(corps.contains(bouton)).toBe(false);
    }
  });
});

describe("ce qui reste à saisir", () => {
  it("le seul manquant, les deux, ou rien", () => {
    expect(resteASaisir("Type", true, true)).toBe("Type et montant à saisir");
    expect(resteASaisir("Type", false, true)).toBe("Montant à saisir");
    expect(resteASaisir("Type", true, false)).toBe("Type à saisir");
    expect(resteASaisir("Catégorie", true, true)).toBe("Catégorie et montant à saisir");
    expect(resteASaisir("Type", false, false)).toBeNull();
  });
});

describe("unités et vocabulaire des fenêtres", () => {
  it("aucun libellé ne porte « (€) » ou « (€/an) » : l'unité est dans la case", () => {
    for (const fichier of [...FENETRES, "pages/FicheClient.tsx"]) {
      expect(libellesDe(fichier).match(/["`][^"`\n]*\(€[^"`\n]*\)["`]/g) ?? [], fichier).toEqual([]);
    }
  });

  it("Désignation, Valorisation, Détenteur : ni « Dénomination », ni « Valeur estimée », ni « Répartition », ni « Titulaire » au libellé", () => {
    // Toute chaîne qui vaut l'un de ces mots, ternaire de libellé compris (`label={x ? "Répartition" : …}`).
    for (const fichier of [...FENETRES, "pages/FicheClient.tsx"]) {
      expect(libellesDe(fichier).match(/["`](Dénomination|Valeur estimée[^"`]*|Répartition|Titulaire)( du crédit)?["`]/g) ?? [], fichier).toEqual([]);
    }
  });
});

const CHOIX = [{ cle: "personne1", libelle: "Pierre" }, { cle: "personne2", libelle: "Marie" }];
const etiquettes = <div role="group" aria-label="Détenteur"><button type="button">Pierre</button></div>;
const champsDuBien = (detenteur: ReactNode) => <>{detenteur}</>;

describe("« + Ajouter un détenteur » sous les étiquettes du détenteur", () => {
  it("sans liste de détenteurs, le bouton est dans le champ « Détenteur », sous les étiquettes", () => {
    render(
      <DetailBien bien={{ type: "Résidence principale" }} choixDetenteurs={CHOIX} surMaj={vi.fn()} surDetenteurs={vi.fn()}
        etiquettesDetenteur={etiquettes} champsDuBien={champsDuBien}
      />,
    );
    const champ = screen.getByTestId("champ-detenteur");
    const bouton = screen.getByRole("button", { name: "Ajouter un détenteur" });
    expect(champ.contains(bouton)).toBe(true);
    // Après les étiquettes, jamais avant.
    expect(within(champ).getByRole("group", { name: "Détenteur" }).compareDocumentPosition(bouton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Ajouter un détenteur" })).toHaveLength(1);
  });

  it("le clic pose le focus sur le menu du détenteur ajouté (le bouton change de place)", () => {
    function Banc() {
      const [detenteurs, setDetenteurs] = useState<{ nom: string; part: string; ref?: string }[]>([]);
      return (
        <DetailBien bien={{ type: "Résidence principale", modeDetention: "indivision", detenteurs }} choixDetenteurs={CHOIX}
          surMaj={vi.fn()} surDetenteurs={setDetenteurs} etiquettesDetenteur={etiquettes} champsDuBien={champsDuBien}
        />
      );
    }
    render(<Banc />);
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un détenteur" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Détenteur 1"));
  });

  /* La ligne ajoutée n'apparaît pas sous toute la grille (adresse, prix,
     date, mode de détention), après un saut. Elle se pose juste sous la rangée du champ
     « Détenteur », dans la même grille, sur toute la largeur ; le bouton
     reste en haut à droite, sous les étiquettes, là où on l'a cliqué. */
  it("une liste de détenteurs saisie : juste sous le champ « Détenteur », avant l'adresse ; le bouton ne bouge pas", () => {
    const champsAvecAdresseApres = (detenteur: ReactNode) => <><span data-testid="valorisation" />{detenteur}</>;
    render(
      <DetailBien
        bien={{ type: "Résidence principale", modeDetention: "indivision", detenteurs: [{ nom: "Pierre", part: "50", ref: "personne1" }] }}
        choixDetenteurs={CHOIX} surMaj={vi.fn()} surDetenteurs={vi.fn()}
        etiquettesDetenteur={etiquettes} champsDuBien={champsAvecAdresseApres}
      />,
    );
    const champ = screen.getByTestId("champ-detenteur");
    const bouton = screen.getByRole("button", { name: "Ajouter un détenteur" });
    expect(champ.contains(bouton)).toBe(true);
    const liste = screen.getByTestId("liste-detenteurs");
    // Même grille que le champ, juste après lui, sur toute la largeur.
    expect(liste.parentElement).toBe(champ.parentElement);
    expect(champ.nextElementSibling).toBe(liste);
    expect(liste.className).toMatch(/(^|\s)col-span-full(\s|$)/);
    expect(liste.contains(screen.getByLabelText("Détenteur 1"))).toBe(true);
    // Avant l'adresse : plus sous toute la grille.
    const adresse = screen.getByLabelText("Adresse du bien");
    expect(liste.compareDocumentPosition(adresse) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Ajouter un détenteur" })).toHaveLength(1);
  });

  it("sans étiquettes (la liste nomme le détenteur, ou fiche seule) : le champ « Détenteur » garde le bouton, la liste suit", () => {
    render(
      <DetailBien
        bien={{ type: "Résidence principale", modeDetention: "indivision", detenteurs: [{ nom: "Pierre", part: "100", ref: "personne1" }] }}
        choixDetenteurs={CHOIX} surMaj={vi.fn()} surDetenteurs={vi.fn()}
        etiquettesDetenteur={null} champsDuBien={champsDuBien}
      />,
    );
    const champ = screen.getByTestId("champ-detenteur");
    expect(champ.contains(screen.getByRole("button", { name: "Ajouter un détenteur" }))).toBe(true);
    expect(champ.nextElementSibling).toBe(screen.getByTestId("liste-detenteurs"));
  });
});

const unPret: Credit = {
  id: "p1", type: "immo_locatif", titulaire: "personne1", bien_id: "bien:0", nature: "", periodicite: "mensuelle",
  origine: "bien", capital_initial: "", taux_nominal_pct: "", duree_mois: "", date_deblocage: "",
  capital_restant_du: "", mensualite: "", preteur: "",
};
const ligne = (champs: Partial<LignePlacement>): LignePlacement => ({
  type: "", etablissement: "", encours: "", dateOuverture: "", ...champs,
});

describe("un seul style de sous-ajout dans les fenêtres", () => {
  it("« Ajouter un détenteur », « Ajouter un prêt » et « Ajouter un versement » ont le même bouton", () => {
    render(
      <>
        <DetailBien bien={{ type: "Résidence principale" }} choixDetenteurs={CHOIX} surMaj={vi.fn()} surDetenteurs={vi.fn()} />
        <CreditDuBien
          nomDuBien="T2 Tours" bien={{ id: "bien:0", libelle: "T2 Tours" }} credits={[unPret]} biens={[]} personnes={[]}
          surAjouter={vi.fn()} surMaj={vi.fn()} surRetirer={vi.fn()} surRetirerTout={vi.fn()}
        />
        <BlocPlacements
          bloc="investie" icone={null} placements={[ligne({ type: "Assurance-vie", encours: "1000" })]}
          ouvert={{ rang: 0, neuf: false }} enNombre={(s) => Number(s) || 0} classeLigne={() => ""}
          detenteur={() => null} etiquette={() => null} surOuvrir={vi.fn()} surFermer={vi.fn()} surMaj={vi.fn()}
          surDupliquer={vi.fn()} surSupprimer={vi.fn()} surAjouter={vi.fn()} lectureSeule={false}
        />
      </>,
    );
    // La fenêtre modale du placement masque le reste aux lecteurs d'écran : `hidden`.
    const boutons = [
      screen.getByRole("button", { name: "Ajouter un détenteur", hidden: true }),
      screen.getByRole("button", { name: "Ajouter un prêt", hidden: true }),
      screen.getByRole("button", { name: /^Ajouter un versement complémentaire/ }),
    ];
    for (const bouton of boutons) expect(bouton).toHaveAttribute("data-sous-ajout");
    expect(new Set(boutons.map((b) => b.className)).size).toBe(1);
  });

  it("aucun ancien style de sous-ajout ne reste : ni lien souligné, ni pilule « Ajouter un … »", () => {
    for (const fichier of FENETRES) {
      const texte = source(fichier);
      expect(texte, fichier).not.toMatch(/hover:underline/);
      expect(texte.match(/<Button[^>]*>\s*<Plus[^>]*\/>\s*Ajouter un/g) ?? [], fichier).toEqual([]);
    }
  });
});

describe("un menu vide est vide", () => {
  it("fenêtre du bien et prêt du bien : aucun texte ni « - » dans un menu sans choix", () => {
    render(
      <>
        <DetailBien bien={{ type: "Investissement locatif" }} choixDetenteurs={CHOIX} surMaj={vi.fn()} surDetenteurs={vi.fn()} />
        <CreditDuBien
          nomDuBien="T2 Tours" bien={{ id: "bien:0", libelle: "T2 Tours" }} credits={[unPret]} biens={[]} personnes={[]}
          surAjouter={vi.fn()} surMaj={vi.fn()} surRetirer={vi.fn()} surRetirerTout={vi.fn()}
        />
      </>,
    );
    for (const menu of ["Mode de détention", "Mode de location", "Imposition des loyers", "Type de prêt"]) {
      expect(screen.getByRole("combobox", { name: menu }).textContent, menu).toBe("");
    }
  });
});
