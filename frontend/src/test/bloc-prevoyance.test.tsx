/**
 * La prévoyance, par personne : couvert ou non ;
 * si oui, assureur, cotisation et garanties ; dans tous les cas, « à auditer »
 * ou « à proposer ». Une ligne par personne, clé commune au foyer.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BlocPrevoyance, type LignePrevoyance } from "@/components/crm/BlocPrevoyance";

const PERSONNES = [{ cle: "personne1", libelle: "Pierre" }, { cle: "personne2", libelle: "Marie" }];

function afficher(lignes: LignePrevoyance[]) {
  const onChange = vi.fn();
  render(<BlocPrevoyance personnes={PERSONNES} lignes={lignes} onChange={onChange} />);
  return onChange;
}

function choisir(menu: HTMLElement, option: string) {
  fireEvent.keyDown(menu, { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: option }));
}

describe("une carte par personne du foyer", () => {
  it("nomme chaque personne et ne demande que la couverture tant qu'elle n'est pas dite", () => {
    afficher([]);
    expect(screen.getByText("Pierre")).toBeInTheDocument();
    expect(screen.getByText("Marie")).toBeInTheDocument();
    expect(screen.queryByText("Assureur")).not.toBeInTheDocument();
    expect(screen.queryByText("Décès")).not.toBeInTheDocument();
  });

  it("« Couvert : oui » ouvre l'assureur, la cotisation et les garanties", () => {
    afficher([{ attribution: "personne1", couvert: "oui" }]);
    expect(screen.getByText("Assureur")).toBeInTheDocument();
    expect(screen.getByText("Cotisation mensuelle (€)")).toBeInTheDocument();
    expect(screen.getByText("Décès")).toBeInTheDocument();
    expect(screen.getByText("Incapacité")).toBeInTheDocument();
    expect(screen.getByText("Invalidité")).toBeInTheDocument();
  });

  it("« Couvert : non » n'ouvre rien, le statut reste proposé", () => {
    afficher([{ attribution: "personne1", couvert: "non" }]);
    expect(screen.queryByText("Assureur")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Statut de la prévoyance de Pierre")).toBeInTheDocument();
  });

  it("les indemnités journalières n'apparaissent qu'avec l'incapacité cochée", () => {
    afficher([{ attribution: "personne1", couvert: "oui" }]);
    expect(screen.queryByLabelText("Indemnités journalières de Pierre")).not.toBeInTheDocument();
  });

  it("incapacité cochée : les indemnités journalières se saisissent", () => {
    afficher([{ attribution: "personne1", couvert: "oui", incapacite: true }]);
    expect(screen.getByLabelText("Indemnités journalières de Pierre")).toBeInTheDocument();
  });
});

describe("la saisie écrit la ligne de la bonne personne", () => {
  it("crée la ligne de la personne qui n'en avait pas, sans toucher à l'autre", () => {
    const onChange = afficher([{ attribution: "personne2", couvert: "non" }]);
    choisir(screen.getByLabelText("Couverture de Pierre"), "Oui");
    expect(onChange).toHaveBeenCalledWith([
      { attribution: "personne2", couvert: "non" },
      { attribution: "personne1", couvert: "oui" },
    ]);
  });

  it("corrige la ligne existante sans en ajouter une seconde", () => {
    const onChange = afficher([{ attribution: "personne1", couvert: "oui", assureur: "Assureur A" }]);
    fireEvent.change(screen.getByDisplayValue("Assureur A"), { target: { value: "Assureur B" } });
    expect(onChange).toHaveBeenCalledWith([{ attribution: "personne1", couvert: "oui", assureur: "Assureur B" }]);
  });

  it("le statut dit si la prévoyance est à auditer ou à proposer", () => {
    const onChange = afficher([{ attribution: "personne1", couvert: "non" }]);
    choisir(screen.getByLabelText("Statut de la prévoyance de Pierre"), "À proposer");
    expect(onChange).toHaveBeenCalledWith([{ attribution: "personne1", couvert: "non", statut: "a_proposer" }]);
  });

  it("une garantie se coche", () => {
    const onChange = afficher([{ attribution: "personne1", couvert: "oui" }]);
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(onChange).toHaveBeenCalledWith([{ attribution: "personne1", couvert: "oui", deces: true }]);
  });
});
