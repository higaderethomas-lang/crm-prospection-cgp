/**
 * Les fenêtres de saisie : gardes de mise en page.
 *
 * - Un seul pied (`PiedFenetre`) pour l'actif, le bien, le
 *   crédit et le revenu : « Supprimer » à gauche, l'aide « ... à saisir »,
 *   « Annuler », « Enregistrer » à droite, dans cet ordre ; un bouton sans
 *   objet est absent, sa colonne reste posée. Pas d'« Annuler » sur une ligne
 *   d'actif existante complète.
 * - Le même prêt, un seul composant de champs (`ChampsDuPret`) et une
 *   seule grille dans la fenêtre du bien et dans celle du crédit, dans le même
 *   ordre ; la fenêtre du bien n'a ni bien rattaché ni détenteur.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CreditDuBien } from "@/components/crm/CreditDuBien";
import { FenetreCredit } from "@/components/crm/FenetreCredit";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { FenetreRevenu } from "@/components/crm/revenus/FenetreRevenu";
import type { LigneRevenu, TitulaireRevenu } from "@/lib/bilan-revenus";
import type { Credit } from "@/lib/bilan-credits";
import type { ContexteDetenteur } from "@/lib/detenteur";

const source = (chemin: string) => readFileSync(resolve(__dirname, "..", chemin), "utf8");

const PERSONNES = [
  { cle: "personne1" as const, libelle: "Bernard" },
  { cle: "personne2" as const, libelle: "Wilfrid" },
];
const BIENS = [
  { id: "bien:0", libelle: "T2 Tours", type: "Investissement locatif", description: "T2 Tours", titulaire: "foyer" as const },
];
const CREDIT: Credit = {
  id: "c1", type: "immo_locatif", libelle: "", preteur: "Banque Exemple", titulaire: "foyer",
  bien_id: "bien:0", nature: "amortissable", periodicite: "mensuelle", capital_initial: "200000",
  taux_nominal_pct: "1,5", duree_mois: "240", date_deblocage: "2021-01-01",
  capital_restant_du: "", mensualite: "",
};
const CTX: ContexteDetenteur<TitulaireRevenu> = {
  personnes: ["personne1", "personne2"], commun: "foyer", personneOuverte: null, coupleEnCommunaute: true,
};
const REVENU = {
  id: "r1", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "45000", abattement: "auto",
} as unknown as LigneRevenu;
const CATEGORIES = [{ code: "traitements_salaires", libelle: "Traitements et salaires" }];

/** Les boutons du pied, colonne par colonne, dans l'ordre du document. */
function pied() {
  const element = within(screen.getByRole("dialog")).getByTestId("pied-fenetre");
  const noms = (testId: string) => within(within(element).getByTestId(testId)).queryAllByRole("button")
    .map((b) => b.textContent?.trim());
  return { element, gauche: noms("pied-gauche"), droite: noms("pied-droite") };
}

describe("un seul pied pour toutes les fenêtres de saisie", () => {
  it("actif existant complet : Supprimer | Enregistrer (pas d'Annuler)", () => {
    render(
      <FenetreActif titre="Livret A" idLigne="l0" neuf={false} lectureSeule={false} surFermer={vi.fn()}
        surSupprimer={vi.fn()} manquants={{ type: false, montant: false }}
      ><div /></FenetreActif>,
    );
    expect(pied()).toMatchObject({ gauche: ["Supprimer"], droite: ["Enregistrer"] });
  });

  it("actif neuf incomplet : rien à gauche | aide, Annuler, Enregistrer", () => {
    render(
      <FenetreActif titre="Ajouter : Livret" idLigne="l0" neuf lectureSeule={false} surFermer={vi.fn()}
        surSupprimer={vi.fn()} manquants={{ type: false, montant: true }}
      ><div /></FenetreActif>,
    );
    const { element, gauche, droite } = pied();
    expect(gauche).toEqual([]);
    expect(droite).toEqual(["Annuler", "Enregistrer"]);
    // L'aide d'abord, à gauche des boutons de la colonne de droite.
    const colonne = within(element).getByTestId("pied-droite");
    expect(colonne.firstElementChild).toHaveTextContent("Montant à saisir");
    // « Enregistrer » cite l'aide qui dit pourquoi il est éteint.
    const enregistrer = within(element).getByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toBeDisabled();
    expect(document.getElementById(enregistrer.getAttribute("aria-describedby") ?? "")).toHaveTextContent("Montant à saisir");
  });

  it("crédit existant : Supprimer (confirmé) | Annuler, Enregistrer", () => {
    const onSupprimer = vi.fn();
    render(
      <FenetreCredit credit={CREDIT} biens={BIENS} personnes={PERSONNES} onValider={vi.fn()} onFermer={vi.fn()}
        onSupprimer={onSupprimer}
      />,
    );
    expect(pied()).toMatchObject({ gauche: ["Supprimer"], droite: ["Annuler", "Enregistrer"] });
    fireEvent.click(within(pied().element).getByRole("button", { name: "Supprimer" }));
    expect(onSupprimer).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Supprimer" }));
    expect(onSupprimer).toHaveBeenCalledTimes(1);
  });

  it("crédit neuf : rien à supprimer, la colonne de gauche reste posée", () => {
    render(
      <FenetreCredit credit={{ ...CREDIT, capital_initial: "" }} neuf biens={BIENS} personnes={PERSONNES}
        onValider={vi.fn()} onFermer={vi.fn()} onSupprimer={vi.fn()}
      />,
    );
    const { element, gauche, droite } = pied();
    expect(gauche).toEqual([]);
    expect(droite).toEqual(["Annuler", "Enregistrer"]);
    expect(within(element).getByTestId("pied-droite").firstElementChild)
      .toHaveTextContent("Capital, mensualité ou restant dû à saisir");
  });

  it("revenu existant : Supprimer | Annuler, Enregistrer", () => {
    render(
      <FenetreRevenu ligne={REVENU} neuf={false} personnes={PERSONNES} ctxDetenteur={CTX} categories={CATEGORIES}
        parametres={undefined} surEnregistrer={vi.fn()} surSupprimer={vi.fn()} surFermer={vi.fn()}
      />,
    );
    expect(pied()).toMatchObject({ gauche: ["Supprimer"], droite: ["Annuler", "Enregistrer"] });
  });

  it("revenu neuf : rien à supprimer | Annuler, Enregistrer", () => {
    render(
      <FenetreRevenu ligne={REVENU} neuf personnes={PERSONNES} ctxDetenteur={CTX} categories={CATEGORIES}
        parametres={undefined} surEnregistrer={vi.fn()} surSupprimer={vi.fn()} surFermer={vi.fn()}
      />,
    );
    expect(pied()).toMatchObject({ gauche: [], droite: ["Annuler", "Enregistrer"] });
  });

  it("le même style partout : les fenêtres passent par `PiedFenetre`, plus aucun `DialogFooter` à la main", () => {
    for (const fichier of [
      "components/crm/patrimoine/FenetreActif.tsx", "components/crm/FenetreCredit.tsx", "components/crm/revenus/FenetreRevenu.tsx",
    ]) {
      const texte = source(fichier);
      expect(texte, fichier).toMatch(/<PiedFenetre\b/);
      expect(texte, fichier).not.toMatch(/<DialogFooter\b/);
    }
  });
});

/** Une rangée de grille (`RangeeSouple`). */
const GRILLE = ".grid[style*=\"grid-template-columns\"]";
/** Les libellés des champs, dans l'ordre, rangée de grille par rangée de grille. */
function rangees(conteneur: HTMLElement): string[][] {
  return [...conteneur.querySelectorAll<HTMLElement>(GRILLE)].map((rangee) =>
    [...rangee.children].map((champ) => champ.querySelector(".text-xs")?.textContent?.trim() ?? ""));
}
const PRET = [
  "Type de prêt", "Établissement prêteur", "Capital emprunté", "Date de début", "Durée (mois)", "Taux (%)",
  "Mensualité", "Capital restant dû", "Date de fin (calculée)",
];

describe("le même prêt, la même disposition dans les deux fenêtres", () => {
  it("fenêtre du bien : le prêt seul, sur sa grille", () => {
    render(
      <CreditDuBien nomDuBien="T2 Tours" bien={BIENS[0]} credits={[{ ...CREDIT, origine: "bien" }]} biens={BIENS}
        personnes={PERSONNES} surAjouter={vi.fn()} surMaj={vi.fn()} surRetirer={vi.fn()} surRetirerTout={vi.fn()}
      />,
    );
    expect(rangees(screen.getByTestId("credit-du-bien"))).toEqual([PRET]);
  });

  it("fenêtre du crédit : la même grille, bien rattaché en tête et détenteur 4e", () => {
    render(<FenetreCredit credit={CREDIT} biens={BIENS} personnes={PERSONNES} onValider={vi.fn()} onFermer={vi.fn()} />);
    expect(rangees(screen.getByRole("dialog"))).toEqual([
      ["Bien rattaché", ...PRET.slice(0, 2), "Détenteur", ...PRET.slice(2)],
    ]);
  });

  it("la même grille : le même gabarit de colonnes dans les deux fenêtres", () => {
    const grilleDuPret = (conteneur: HTMLElement) => {
      const grilles = [...conteneur.querySelectorAll<HTMLElement>(GRILLE)];
      return grilles[grilles.length - 1].getAttribute("style");
    };
    const bien = render(
      <CreditDuBien nomDuBien="T2 Tours" bien={BIENS[0]} credits={[{ ...CREDIT, origine: "bien" }]} biens={BIENS}
        personnes={PERSONNES} surAjouter={vi.fn()} surMaj={vi.fn()} surRetirer={vi.fn()} surRetirerTout={vi.fn()}
      />,
    );
    const style = grilleDuPret(screen.getByTestId("credit-du-bien"));
    bien.unmount();
    render(<FenetreCredit credit={CREDIT} biens={BIENS} personnes={PERSONNES} onValider={vi.fn()} onFermer={vi.fn()} />);
    expect(style).toMatch(/grid-template-columns/);
    expect(grilleDuPret(screen.getByRole("dialog"))).toBe(style);
  });

  it("un prêt créé depuis le bien : la fenêtre du crédit a les champs de la fenêtre du bien", () => {
    render(
      <FenetreCredit credit={{ ...CREDIT, origine: "bien" }} biens={BIENS} personnes={PERSONNES}
        onValider={vi.fn()} onFermer={vi.fn()}
      />,
    );
    expect(rangees(screen.getByRole("dialog"))).toEqual([PRET]);
  });

  it("un autre crédit : libellé, établissement, détenteur 3e", () => {
    render(
      <FenetreCredit credit={{ ...CREDIT, type: "consommation", bien_id: null, libelle: "Voiture", titulaire: "personne1" }}
        biens={BIENS} personnes={PERSONNES} onValider={vi.fn()} onFermer={vi.fn()}
      />,
    );
    expect(rangees(screen.getByRole("dialog"))).toEqual([
      ["Libellé", "Établissement prêteur", "Détenteur", ...PRET.slice(2)],
    ]);
  });
});

/** La section Fiscalité de la fiche, du repère de section au suivant. */
function fiscalite(): string {
  const texte = source("pages/FicheClient.tsx");
  const debut = texte.indexOf("═══ FISCALITÉ ═══");
  const fin = texte.indexOf("═══ OBJECTIFS ═══", debut);
  // Un repère renommé ne doit pas rendre la garde vide, donc verte.
  expect(debut).toBeGreaterThan(0);
  expect(fin).toBeGreaterThan(debut);
  return texte.slice(debut, fin);
}

describe("Fiscalité", () => {
  it("la rangée de l'avis tient sur une ligne de libellés : aucun libellé de plus de 24 signes (13rem à 12 px)", () => {
    const rangee = fiscalite().slice(0, fiscalite().indexOf("<EscalierBareme"));
    const libelles = [...rangee.matchAll(/<Field label="([^"]+)"/g)].map((m) => m[1]);
    expect(libelles).toEqual(["Revenus du foyer", "Revenu imposable", "TMI", "Nombre de parts", "Impôt de l'avis"]);
    for (const libelle of libelles) expect(libelle.length, libelle).toBeLessThanOrEqual(24);
  });

  it("aucune unité au libellé : « (€) », « (€/an) », « (%) » partent dans la case", () => {
    for (const texte of [fiscalite(), source("components/crm/ListeDispositifs.tsx")]) {
      expect(texte.match(/(label="|libelle="|<span[^>]*>|<Label[^>]*>)[^"<\n]*\((€|%)[^"<\n]*\)/g) ?? []).toEqual([]);
    }
  });

  it("l'année de fin d'un dispositif ne redit pas son en-tête en placeholder", () => {
    const texte = source("components/crm/ListeDispositifs.tsx");
    expect(texte).not.toMatch(/placeholder="Fin"/);
    expect(texte).toMatch(/placeholder="AAAA"/);
  });
});
