/**
 * Le tableau des moyens d'investissement, seul.
 * Une personne seule : une case par ligne, son total ; anciennes fiches.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { MoyensInvestissement } from "@/components/crm/MoyensInvestissement";
import { ModePresentationContext } from "@/components/commun/ModePresentation";

const SEULE = [{ position: "personne1" as const, libelle: "Bastien" }];

describe("une personne seule", () => {
  it("une case par ligne, sans colonnes ni « Total foyer » ; la case commune d'avant s'y lit", () => {
    render(<MoyensInvestissement fiche={{ effortEpargneMensuel: "500", epargneDisponibleInvestir: "20000" }}
      poser={vi.fn()} personnes={SEULE} patrimoineFinancier={100_000} />);
    const capacite = screen.getByRole("group", { name: "Capacité d'épargne mensuelle" });
    expect(within(capacite).getAllByRole("textbox")).toHaveLength(1);
    expect(within(capacite).getByRole("textbox")).toHaveValue("500");
    expect(screen.queryByText("Total foyer")).toBeNull();
    expect(screen.getByTestId("part-confiee").textContent?.replace(/[\u202f\xa0]/g, " "))
      .toBe("soit 20 % du patrimoine financier · indicatif");
  });

  it("la saisie range tout dans le total : la case commune d'avant et les cases par personne se vident", () => {
    const poser = vi.fn();
    render(<MoyensInvestissement fiche={{ effortEpargneMensuel: "500", effortEpargneMensuelPersonne1: "100" }}
      poser={poser} personnes={SEULE} patrimoineFinancier={0} />);
    fireEvent.change(within(screen.getByRole("group", { name: "Capacité d'épargne mensuelle" })).getByRole("textbox"),
      { target: { value: "700" } });
    expect(poser.mock.calls).toEqual([
      ["effortEpargneMensuelPersonne1", ""], ["effortEpargneMensuel", ""], ["effortEpargneMensuelFoyer", "700"],
    ]);
  });

  it("une enveloppe ne se saisit pas négative ; sans patrimoine financier, pas de part", () => {
    const poser = vi.fn();
    render(<MoyensInvestissement fiche={{}} poser={poser} personnes={SEULE} patrimoineFinancier={0} />);
    fireEvent.change(within(screen.getByRole("group", { name: "Enveloppe confiée" })).getByRole("textbox"),
      { target: { value: "-5000" } });
    expect(poser).toHaveBeenLastCalledWith("epargneDisponibleInvestir", "5000");
    expect(screen.queryByTestId("part-confiee")).toBeNull();
  });
});

describe("en « Présentation client », les moyens se saisissent", () => {
  it("les lignes vides restent, avec leurs cases ; l'ancienne case commune s'efface", () => {
    const COUPLE = [{ position: "personne1" as const, libelle: "Bastien" }, { position: "personne2" as const, libelle: "Mireille" }];
    render(
      <ModePresentationContext.Provider value>
        <MoyensInvestissement fiche={{ effortEpargneMensuel: "300" }} poser={vi.fn()} personnes={COUPLE} patrimoineFinancier={0} />
      </ModePresentationContext.Provider>,
    );
    expect(within(screen.getByRole("group", { name: "Enveloppe confiée" })).getAllByRole("textbox")).toHaveLength(3);
    expect(screen.getByRole("button", { name: "effacer" })).toBeInTheDocument();
  });
});
