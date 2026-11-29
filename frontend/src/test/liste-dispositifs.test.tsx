/**
 * Déductions, réductions et crédits d'impôt en
 * UNE liste, un « Ajouter » qui ajoute une ligne. Chaque ligne : type,
 * dispositif dans la liste propre au type (« Autre » en saisie libre), montant.
 * Le stockage reste les trois listes d'avant (`dispositifsDeductions`,
 * `dispositifsReductions`, `dispositifsCredits`) : le calcul de l'impôt et le
 * bilan imprimé les lisent, et les lignes d'avant se retrouvent sans migration.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  DISPOSITIFS_PAR_TYPE, ListeDispositifs, changerDeType, type LignesParType,
} from "@/components/crm/ListeDispositifs";
import type { LigneDispositif } from "@/lib/bilan-fiscalite";
import { confirmerSuppression } from "./aide-confirmation";

const VIDE: LignesParType = { deduction: [], reduction: [], credit: [] };

function afficher(lignes: Partial<LignesParType> = {}, repris: { libelle: string; montant: number }[] = []) {
  const onChange = vi.fn();
  render(<ListeDispositifs lignes={{ ...VIDE, ...lignes }} repris={repris} onChange={onChange} />);
  return onChange;
}

const PINEL: LigneDispositif = { dispositif: "Pinel", montant: "5 000", anneeFin: "2030" };

describe("les listes de dispositifs, propres à chaque type", () => {
  it("portent les dispositifs demandés", () => {
    expect(DISPOSITIFS_PAR_TYPE.deduction).toEqual(["Versements PER", "Pensions alimentaires", "Déficit foncier", "Monuments historiques"]);
    expect(DISPOSITIFS_PAR_TYPE.reduction).toEqual(["Dons", "Pinel", "Denormandie", "Malraux", "Censi-Bouvard", "FCPI / FIP", "IR-PME", "Girardin"]);
    expect(DISPOSITIFS_PAR_TYPE.credit).toEqual(["Emploi à domicile", "Frais de garde des jeunes enfants"]);
  });
});

describe("une ligne de dispositif", () => {
  it("« Ajouter » ajoute une ligne vide", () => {
    const onChange = afficher();
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un dispositif fiscal" }));
    expect(onChange).toHaveBeenCalledWith({ ...VIDE, deduction: [{ dispositif: "", montant: "", anneeFin: "" }] });
  });

  it("n'affiche pas d'en-tête de colonnes sans ligne", () => {
    afficher();
    expect(screen.queryByText("Dispositif")).not.toBeInTheDocument();
  });

  it("montre les lignes d'avant, chacune avec son type", () => {
    afficher({ reduction: [PINEL], credit: [{ dispositif: "Emploi à domicile", montant: "1000", anneeFin: "" }] });
    expect(screen.getByLabelText("Type de la ligne 1")).toHaveTextContent("Réduction");
    expect(screen.getByLabelText("Dispositif de la ligne 1")).toHaveTextContent("Pinel");
    expect(screen.getByLabelText("Type de la ligne 2")).toHaveTextContent("Crédit d'impôt");
  });

  it("le dispositif se choisit dans la liste du type", async () => {
    const onChange = afficher({ reduction: [{ dispositif: "", montant: "", anneeFin: "" }] });
    fireEvent.keyDown(screen.getByLabelText("Dispositif de la ligne 1"), { key: "Enter" });
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([...DISPOSITIFS_PAR_TYPE.reduction, "Autre"]);
    fireEvent.click(screen.getByRole("option", { name: "Girardin" }));
    expect(onChange).toHaveBeenCalledWith({ ...VIDE, reduction: [{ dispositif: "Girardin", montant: "", anneeFin: "" }] });
  });

  it("« Autre » ouvre la saisie libre ; un libellé hors liste se relit en « Autre »", () => {
    const onChange = afficher({ credit: [{ dispositif: "Garde d'enfants", montant: "800", anneeFin: "" }] });
    expect(screen.getByLabelText("Dispositif de la ligne 1")).toHaveTextContent("Autre");
    const libre = screen.getByLabelText("Précisez le dispositif de la ligne 1");
    expect(libre).toHaveValue("Garde d'enfants");
    fireEvent.change(libre, { target: { value: "Borne de recharge" } });
    expect(onChange).toHaveBeenCalledWith({ ...VIDE, credit: [{ dispositif: "Borne de recharge", montant: "800", anneeFin: "" }] });
  });

  it("une saisie libre qui commence comme un nom de la liste garde son champ ouvert", () => {
    const onChange = vi.fn();
    const ligne = { dispositif: "Autre", montant: "", anneeFin: "" };
    const { rerender } = render(<ListeDispositifs lignes={{ ...VIDE, reduction: [ligne] }} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Précisez le dispositif de la ligne 1"), { target: { value: "Dons" } });
    rerender(<ListeDispositifs lignes={onChange.mock.calls.at(-1)![0]} onChange={onChange} />);
    expect(screen.getByLabelText("Précisez le dispositif de la ligne 1")).toHaveValue("Dons");
  });

  it("le montant se corrige sans toucher aux autres lignes", () => {
    const autre = { dispositif: "Malraux", montant: "", anneeFin: "" };
    const onChange = afficher({ reduction: [PINEL, autre] });
    fireEvent.change(screen.getByLabelText("Montant de la ligne 2"), { target: { value: "3000" } });
    const appel = onChange.mock.calls.at(-1)![0] as LignesParType;
    expect(appel.reduction[0]).toEqual(PINEL);
    expect(appel.reduction[1].montant).toMatch(/3\s?000/);
  });

  it("retire la ligne choisie", () => {
    const autre = { dispositif: "Malraux", montant: "", anneeFin: "" };
    const onChange = afficher({ reduction: [PINEL, autre] });
    fireEvent.click(screen.getByRole("button", { name: "Retirer la ligne 1" }));
    confirmerSuppression("Retirer");
    expect(onChange).toHaveBeenCalledWith({ ...VIDE, reduction: [autre] });
  });

  it("changer le type range la ligne dans l'autre liste", async () => {
    const onChange = afficher({ deduction: [{ dispositif: "", montant: "1200", anneeFin: "" }] });
    fireEvent.keyDown(screen.getByLabelText("Type de la ligne 1"), { key: "Enter" });
    fireEvent.click(await screen.findByRole("option", { name: "Crédit d'impôt" }));
    expect(onChange).toHaveBeenCalledWith({ ...VIDE, credit: [{ dispositif: "", montant: "1200", anneeFin: "" }] });
  });
});

describe("changerDeType", () => {
  it("vide un dispositif de l'ancienne liste, garde une saisie libre", () => {
    const depuis = { ...VIDE, reduction: [PINEL, { dispositif: "Mécénat local", montant: "10", anneeFin: "" }] };
    expect(changerDeType(depuis, "reduction", 0, "deduction")).toEqual({
      ...VIDE, deduction: [{ ...PINEL, dispositif: "" }], reduction: [depuis.reduction[1]],
    });
    expect(changerDeType(depuis, "reduction", 1, "credit").credit).toEqual([depuis.reduction[1]]);
  });
});

describe("ce qui remonte de Charges", () => {
  it("se lit en tête, avec sa mention, sans pouvoir s'y corriger", () => {
    afficher({}, [{ libelle: "Salariés à domicile", montant: 800 }]);
    const ligne = screen.getByText("Salariés à domicile").closest("div")!;
    expect(within(ligne).getByText("repris de Charges")).toBeInTheDocument();
    expect(screen.getByText(/800/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Type de la ligne 1")).not.toBeInTheDocument();
  });
});

describe("les lignes proposées par un bien", () => {
  const PROPOSEE = {
    cle: "bien:0:dispositif:pinel", type: "reduction" as const, dispositif: "Pinel", bien: "T2 Lyon",
    montant: 6_000, anneeFin: "2028",
  };

  it("se lit en grisé avec son montant proposé, et « Confirmer » l'enregistre", () => {
    const onChange = vi.fn();
    render(<ListeDispositifs lignes={VIDE} proposees={[PROPOSEE]} onChange={onChange} />);
    const ligne = screen.getByTestId("proposee-bien:0:dispositif:pinel");
    expect(ligne).toHaveTextContent(/Pinel/);
    expect(ligne).toHaveTextContent(/T2 Lyon/);
    expect(ligne).toHaveTextContent(/6\s000/);
    expect(screen.queryByText(/^Aucun dispositif\./)).not.toBeInTheDocument();
    fireEvent.click(within(ligne).getByRole("button", { name: /Confirmer/ }));
    expect(onChange).toHaveBeenCalledWith({
      ...VIDE,
      reduction: [{ dispositif: "Pinel", montant: "6000", anneeFin: "2028", remplace: "bien:0:dispositif:pinel" }],
    });
  });

  it("sans montant estimable, le dit et confirme une ligne à compléter", () => {
    const onChange = vi.fn();
    render(<ListeDispositifs lignes={VIDE} proposees={[{ ...PROPOSEE, cle: "k", dispositif: "Malraux", montant: undefined, anneeFin: "" }]} onChange={onChange} />);
    expect(screen.getByText("Montant à saisir")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));
    expect(onChange.mock.calls[0][0].reduction[0]).toMatchObject({ dispositif: "Malraux", montant: "", remplace: "k" });
  });
});

/* Le champ « Dispositif » d'une
   ligne neuve est vide, sans texte pré-affiché ; le menu s'ouvre sur la liste du type. */
describe("le champ Dispositif vide", () => {
  it("une ligne neuve : aucun texte dans le champ, la liste du type au menu", () => {
    afficher({ deduction: [{ dispositif: "", montant: "", anneeFin: "" }] });
    const champ = screen.getByLabelText("Dispositif de la ligne 1");
    expect(champ.textContent?.trim()).toBe("");
    fireEvent.keyDown(champ, { key: "ArrowDown" });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([...DISPOSITIFS_PAR_TYPE.deduction, "Autre"]);
  });
});

describe("un ordre d'affichage qui ne touche pas au stockage", () => {
  it("les lignes s'affichent dans l'ordre reçu ; la saisie écrit la ligne à son rang stocké", () => {
    const onChange = vi.fn();
    const deduction: LigneDispositif[] = [
      { dispositif: "Versements PER", montant: "2400", anneeFin: "", remplace: "per:0:personne:m1" },
      { dispositif: "Versements PER", montant: "1200", anneeFin: "", remplace: "per:1:personne:j1" },
    ];
    render(
      <ListeDispositifs
        lignes={{ ...VIDE, deduction }} onChange={onChange}
        ordonner={(affichees) => [...affichees].reverse()}
      />,
    );
    expect((screen.getByLabelText("Montant de la ligne 1") as HTMLInputElement).value).toMatch(/^1\s200$/);
    fireEvent.change(screen.getByLabelText("Montant de la ligne 1"), { target: { value: "1500" } });
    const ecrites = onChange.mock.calls.at(-1)![0].deduction as LigneDispositif[];
    expect(ecrites.map((l) => l.remplace)).toEqual(["per:0:personne:m1", "per:1:personne:j1"]);
    expect(ecrites[1].montant).toBe("1500");
    expect(ecrites[0].montant).toBe("2400");
  });
});
