/**
 * La section Crédit de la fenêtre du bien :
 * - cocher « Crédit en cours » déplie la section DANS la
 *   fenêtre du bien, sans seconde fenêtre ; un seul « Enregistrer » ;
 * - « + Ajouter un prêt » pour plusieurs prêts sur le bien ;
 * - ni « Bien rattaché » ni « Répartition » ;
 * - aucun champ pré-rempli, pas d'alerte « Manque » ;
 * - « Type de prêt », PTZ à 0 % et « PTZ · nom du bien ».
 */
import { useState } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CreditDuBien } from "@/components/crm/CreditDuBien";
import type { Credit } from "@/lib/bilan-credits";

const PERSONNES = [
  { cle: "personne1" as const, libelle: "Bernard" },
  { cle: "personne2" as const, libelle: "Wilfrid" },
];
const BIEN = { id: "bien:0", libelle: "T2 Tours", type: "Investissement locatif", description: "T2 Tours", titulaire: "personne2" as const };

let suivant = 0;
const neuf = (): Credit => ({
  id: `neuf-${suivant += 1}`, type: "immo_locatif", titulaire: "personne2", bien_id: "bien:0", nature: "",
  periodicite: "mensuelle", date_valorisation: "2026-11-25", assurance: { presente: false, garanties: [] },
  origine: "bien", capital_initial: "", taux_nominal_pct: "", duree_mois: "", date_deblocage: "",
  capital_restant_du: "", mensualite: "", preteur: "",
});

/** La fiche, réduite à la liste des crédits du bien, écrite au fil de l'eau. */
function Banc({ depart = [], detteDAvant = false, surRetirerTout = vi.fn() }: {
  depart?: Credit[]; detteDAvant?: boolean; surRetirerTout?: () => void;
}) {
  const [credits, setCredits] = useState<Credit[]>(depart);
  return (
    <>
      <CreditDuBien
        nomDuBien="T2 Tours" bien={BIEN} credits={credits} biens={[BIEN]} personnes={PERSONNES}
        detteDAvant={detteDAvant}
        surAjouter={() => setCredits((l) => [...l, neuf()])}
        surMaj={(id, patch) => setCredits((l) => l.map((c) => (c.id === id ? { ...c, ...patch } : c)))}
        surRetirer={(id) => setCredits((l) => l.filter((c) => c.id !== id))}
        surRetirerTout={() => { surRetirerTout(); setCredits([]); }}
      />
      <output data-testid="etat">{JSON.stringify(credits)}</output>
    </>
  );
}
const etat = (): Credit[] => JSON.parse(screen.getByTestId("etat").textContent ?? "[]");
const prets = () => screen.queryAllByTestId("pret-du-bien");
const libelles = (bloc: HTMLElement) => [...bloc.querySelectorAll("label > span")].map((l) => l.textContent?.trim());
const choisir = (bloc: HTMLElement, menu: string, option: string) => {
  fireEvent.keyDown(within(bloc).getByRole("combobox", { name: menu }), { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: option }));
};

describe(" : la section Crédit dans la fenêtre du bien", () => {
  it("cocher « Crédit en cours » déplie le prêt sur place, sans seconde fenêtre", () => {
    render(<Banc />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(prets()).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
  });

  it("ni « Bien rattaché » ni « Répartition », le type de prêt en tête", () => {
    render(<Banc />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    expect(libelles(prets()[0])).toEqual([
      "Type de prêt", "Établissement prêteur", "Capital emprunté", "Date de début",
      "Durée (mois)", "Taux (%)", "Mensualité", "Capital restant dû", "Date de fin (calculée)",
    ]);
  });

  it("aucun champ pré-rempli, ni proposé en grisé", () => {
    render(<Banc />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    const bloc = prets()[0];
    for (const champ of ["Établissement prêteur", "Capital emprunté", "Date de début", "Durée (mois)", "Taux (%)", "Mensualité", "Capital restant dû"]) {
      const saisie = within(bloc).getByLabelText(champ) as HTMLInputElement;
      expect(saisie.value).toBe("");
      // Seul le gabarit du champ de date se montre, jamais une valeur.
      expect(saisie.placeholder ?? "").toBe(champ === "Date de début" ? "JJ/MM/AAAA" : "");
    }
    expect(within(bloc).getByRole("combobox", { name: "Type de prêt" }).textContent).toBe("");
  });

  it("la saisie s'écrit au fil de l'eau sur le prêt du bien", () => {
    render(<Banc />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    fireEvent.change(within(prets()[0]).getByLabelText("Établissement prêteur"), { target: { value: "Banque Exemple" } });
    expect(etat()[0]).toMatchObject({ preteur: "Banque Exemple", bien_id: "bien:0", titulaire: "personne2" });
  });

  it("décocher demande confirmation, puis retire les prêts du bien", () => {
    const surRetirerTout = vi.fn();
    render(<Banc depart={[neuf()]} surRetirerTout={surRetirerTout} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    expect(surRetirerTout).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Retirer" }));
    expect(surRetirerTout).toHaveBeenCalledTimes(1);
    expect(prets()).toHaveLength(0);
  });

  it("une dette d'avant sans prêt : la case est cochée, le prêt se saisit", () => {
    render(<Banc detteDAvant />);
    expect(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" })).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Saisir le prêt" }));
    expect(prets()).toHaveLength(1);
  });
});

describe("plusieurs prêts sur un bien", () => {
  it("« + Ajouter un prêt » : PTZ de 60 000 € et prêt classique, chacun nommé ; le PTZ à 0 % fait 250 €/mois", () => {
    render(<Banc />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    const premier = prets()[0];
    choisir(premier, "Type de prêt", "PTZ");
    const taux = within(premier).getByLabelText("Taux (%)") as HTMLInputElement;
    expect(taux.value).toBe("0");
    expect(taux.readOnly).toBe(true);
    fireEvent.change(within(premier).getByLabelText("Capital emprunté"), { target: { value: "60000" } });
    fireEvent.change(within(premier).getByLabelText("Durée (mois)"), { target: { value: "240" } });
    fireEvent.change(within(premier).getByLabelText("Date de début"), { target: { value: "2023-09-01" } });
    // 60 000 € / 240 mois, sans intérêt.
    // P3-11 : le calcul se lit sous le champ, le champ reste vide, sans placeholder.
    expect(within(premier).getByTestId("mensualite-calculee").textContent?.replace(/\s/g, "")).toBe("Calculée:250€");
    expect((within(premier).getByLabelText("Mensualité") as HTMLInputElement).placeholder).toBe("");

    fireEvent.click(screen.getByRole("button", { name: "Ajouter un prêt" }));
    expect(prets()).toHaveLength(2);
    const second = prets()[1];
    choisir(second, "Type de prêt", "Amortissable");
    fireEvent.change(within(second).getByLabelText("Capital emprunté"), { target: { value: "150000" } });
    // Second prêt incomplet : mensualité vide, aucune alerte.
    expect(within(second).queryByTestId("mensualite-calculee")).toBeNull();
    expect(screen.queryByText(/Manque/)).toBeNull();
    expect(prets().map((p) => p.querySelector("p")?.textContent)).toEqual([
      "PTZ · T2 Tours", "Prêt investissement locatif · T2 Tours",
    ]);
    expect(etat().map((c) => [c.nature, c.taux_nominal_pct])).toEqual([["ptz", "0"], ["amortissable", ""]]);
  });

  it("quitter le PTZ retire le 0 % qu'il avait posé", () => {
    render(<Banc />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Crédit en cours sur T2 Tours" }));
    choisir(prets()[0], "Type de prêt", "PTZ");
    choisir(prets()[0], "Type de prêt", "In fine");
    expect(etat()[0]).toMatchObject({ nature: "in_fine", taux_nominal_pct: "" });
  });

  it("un prêt parmi plusieurs se supprime seul, après confirmation", () => {
    render(<Banc depart={[{ ...neuf(), nature: "ptz" }, neuf()]} />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer le prêt PTZ · T2 Tours" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Supprimer" }));
    expect(etat().map((c) => c.nature)).toEqual([""]);
  });
});

/* Deux prêts du même bien, chacun nommé sans numéro quand leur type les
   distingue ; au même nom, tous deux numérotés, jamais un seul. */
describe("le nom des prêts d'un bien", () => {
  const nomsAffiches = () => prets().map((p) => p.querySelector("p")?.textContent);

  it("prêt d'avant et PTZ ajouté : « Prêt investissement locatif · T2 Tours » et « PTZ · T2 Tours »", () => {
    render(<Banc depart={[{ ...neuf(), nature: "amortissable", capital_initial: "150000" }]} />);
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un prêt" }));
    choisir(prets()[1], "Type de prêt", "PTZ");
    expect(nomsAffiches()).toEqual(["Prêt investissement locatif · T2 Tours", "PTZ · T2 Tours"]);
  });

  it("un prêt ajouté, type pas encore choisi : les deux portent un numéro", () => {
    render(<Banc depart={[{ ...neuf(), nature: "amortissable", capital_initial: "150000" }]} />);
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un prêt" }));
    expect(nomsAffiches()).toEqual(["Prêt investissement locatif · T2 Tours (1)", "Prêt investissement locatif · T2 Tours (2)"]);
  });
});
