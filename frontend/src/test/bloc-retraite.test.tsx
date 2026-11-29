/**
 * Le bloc Retraite de l'étiquette Revenus.
 * « Retraite » devient un titre de bloc, au même format que les autres titres
 * de l'étiquette ; un seul en-tête de colonnes « Âge de départ » · « Pension
 * de retraite (€/mois) », puis une ligne par personne ; plus de libellés
 * redits au-dessus de chaque ligne ; prénoms, champs et en-têtes sur la même
 * grille ; « Facultatif » conservé, à la taille de « €/mois ».
 *
 * La pension se saisit et se lit en €/mois, stockée en €/an.
 *
 * Roster fictif fermé : Paul Lefort, Marie Lefort.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BlocRetraite, GRILLE_RETRAITE, LigneRetraite } from "@/components/crm/BlocRetraite";
import { BlocRevenus } from "@/components/crm/BlocRevenus";
import { annuelDepuisMensuel, mensuelAffiche } from "@/lib/pension-mensuelle";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

const REFERENTIEL = {
  revenus: { categories: [], titulaires: [], periodicites: [] },
  hypotheses: [],
  parametres: { millesime: 2026, revenus: {} },
} as unknown as ReferentielBilan;

const sansEspaces = (texte: string) => texte.replace(/[\s\u202f\xa0]/g, "");

function monter(surModifier = vi.fn()) {
  render(
    <BlocRetraite>
      <LigneRetraite libelle="Paul" ageDepart="64" pension="24000" surModifier={(p) => surModifier("Paul", p)} />
      <LigneRetraite libelle="Marie" ageDepart="" pension="" surModifier={(p) => surModifier("Marie", p)} />
    </BlocRetraite>,
  );
  return surModifier;
}

describe("« Retraite », un titre de bloc", () => {
  it("le même élément et les mêmes classes que le titre « Revenus » de l'étiquette", () => {
    monter();
    const retraite = screen.getByText("Retraite");
    render(<BlocRevenus lignes={[]} biens={[]} personnes={[]} referentiel={REFERENTIEL} onChange={vi.fn()} />);
    const revenus = screen.getByText("Revenus");
    expect(retraite.tagName).toBe(revenus.tagName);
    expect(retraite.className).toBe(revenus.className);
    expect(retraite.className).toContain("typo-card-title");
    // Une carte à elle, plus un libellé au bas de la carte des revenus.
    expect(retraite.closest(".marque-card")).not.toBe(revenus.closest(".marque-card"));
  });
});

describe("un seul en-tête de colonnes, une ligne par personne", () => {
  it("« Âge de départ » et « Pension de retraite (€/mois) » une seule fois, dans l'en-tête", () => {
    monter();
    const entete = screen.getByTestId("entete-retraite");
    expect(Array.from(entete.children).map((c) => c.textContent)).toEqual(["", "Âge de départ", "Pension de retraite (€/mois)", ""]);
    expect(screen.getAllByText(/^Âge de départ$/)).toHaveLength(1);
    expect(screen.getAllByText(/^Pension de retraite/)).toHaveLength(1);
    for (const ligne of screen.getAllByTestId("retraite-de-la-personne")) {
      expect(ligne).not.toHaveTextContent(/Âge de départ|Pension de retraite/);
      expect(ligne.querySelector("label")).toBeNull();
    }
  });

  it("prénom, âge, pension : la même grille et les mêmes colonnes que l'en-tête", () => {
    monter();
    const entete = screen.getByTestId("entete-retraite");
    const lignes = screen.getAllByTestId("retraite-de-la-personne");
    expect(lignes).toHaveLength(2);
    for (const rangee of [entete, ...lignes]) {
      for (const classe of GRILLE_RETRAITE.split(" ")) expect(rangee.classList).toContain(classe);
      expect(rangee.children).toHaveLength(4);
    }
    const [paul, marie] = lignes;
    expect(paul.children[0].textContent).toBe("Paul");
    expect(marie.children[0].textContent).toBe("Marie");
    // Colonne 2 : l'âge ; colonne 3 : la pension (le cadre de son unité).
    expect(paul.children[1]).toBe(screen.getByLabelText("Âge de départ à la retraite de Paul"));
    expect(paul.children[2]).toContainElement(screen.getByLabelText("Pension de retraite estimée de Paul"));
    expect(marie.children[1]).toBe(screen.getByLabelText("Âge de départ à la retraite de Marie"));
    expect(marie.children[2]).toContainElement(screen.getByLabelText("Pension de retraite estimée de Marie"));
  });

  it("le nom accessible de chaque case reprend le libellé de sa colonne (WCAG 2.5.3)", () => {
    monter();
    expect(screen.getByLabelText("Âge de départ à la retraite de Paul").getAttribute("aria-label")).toContain("Âge de départ");
    expect(screen.getByLabelText("Pension de retraite estimée de Paul").getAttribute("aria-label")).toContain("Pension de retraite");
  });

  it("« Facultatif » reste dans la case de la pension, à la taille de « €/mois » (12 px)", () => {
    monter();
    const champ = screen.getByLabelText("Pension de retraite estimée de Marie") as HTMLInputElement;
    expect(champ.placeholder).toBe("Facultatif");
    expect(champ.className).toContain("placeholder:text-xs");
    const unite = within(champ.parentElement!).getByText("€/mois");
    expect(unite.className).toContain("text-xs");
  });
});

describe("saisie en €/mois, stockage en €/an", () => {
  it("1 000 €/mois saisis s'enregistrent 12 000 €/an", () => {
    const surModifier = monter();
    fireEvent.change(screen.getByLabelText("Pension de retraite estimée de Marie"), { target: { value: "1000" } });
    expect(surModifier).toHaveBeenLastCalledWith("Marie", { pensionRetraiteEstimee: "12000" });
  });

  it("24 000 €/an stockés se lisent 2 000 €/mois", () => {
    monter();
    expect(sansEspaces((screen.getByLabelText("Pension de retraite estimée de Paul") as HTMLInputElement).value)).toBe("2000");
  });

  it("effacer la case efface la pension stockée ; l'âge ne garde que les chiffres", () => {
    const surModifier = monter();
    fireEvent.change(screen.getByLabelText("Pension de retraite estimée de Paul"), { target: { value: "" } });
    expect(surModifier).toHaveBeenLastCalledWith("Paul", { pensionRetraiteEstimee: "" });
    fireEvent.change(screen.getByLabelText("Âge de départ à la retraite de Marie"), { target: { value: "6a2 ans" } });
    expect(surModifier).toHaveBeenLastCalledWith("Marie", { ageDepartRetraite: "62" });
  });

  it.each([
    ["1000", "12000"],
    ["1 000", "12000"],
    ["1234,56", "14814.72"],
    ["0,01", "0.12"],
    ["0", "0"],
    ["15000", "180000"],
    ["", ""],
  ])("annuelDepuisMensuel(%j) = %j", (mensuel, annuel) => {
    expect(annuelDepuisMensuel(mensuel)).toBe(annuel);
  });

  it.each([
    ["12000", "1000"],
    ["20000", "1667"],
    ["14814.72", "1235"],
    ["0", "0"],
    ["", ""],
  ])("mensuelAffiche(%j) = %j (à l'euro)", (annuel, mensuel) => {
    expect(mensuelAffiche(annuel)).toBe(mensuel);
  });
});
