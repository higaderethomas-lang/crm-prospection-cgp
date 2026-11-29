/**
 * L'éditeur de détention : un lien principal, et d'autres en parallèle.
 *
 * Cas type : « une SCI a besoin de deux
 * associés, la holding en détient 95 % et la personne physique 5 % en
 * direct ». Ces tests tiennent ce que le geste ÉCRIT dans la société
 * (`detenuPar` / `parts` pour le principal, `autresDetenteurs` pour la
 * suite) et le total qu'il affiche.
 *
 * Roster fictif : Paul Lefort, Lefort Participations, Boucher Immobilier.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { DetentionSociete } from "@/components/crm/DetentionSociete";
import { societeVierge } from "@/pages/FicheClient";

function societe(surcharge: Record<string, unknown> = {}) {
  return { ...societeVierge(), ...surcharge };
}

const HOLDING = societe({ nom: "Lefort Participations", nature: "holding", parts: "100" });

describe("La détention d'une société", () => {
  it("un seul lien par défaut, en direct, et pas de total à afficher", () => {
    render(<DetentionSociete societes={[HOLDING]} rang={0} onChange={vi.fn()} />);
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    expect(screen.queryByText(/Total détenu/)).toBeNull();
  });

  it("« Ajouter un autre détenteur » ouvre un second lien, écrit dans `autresDetenteurs`", () => {
    const sci = societe({ nom: "Boucher Immobilier", detenuPar: HOLDING.id, parts: "95" });
    const onChange = vi.fn();
    render(<DetentionSociete societes={[HOLDING, sci]} rang={1} onChange={onChange} />);

    fireEvent.click(screen.getByText("Ajouter un autre détenteur"));

    expect(onChange).toHaveBeenCalledTimes(1);
    const corrigee = onChange.mock.calls[0][0];
    // Le principal ne bouge pas.
    expect([corrigee.detenuPar, corrigee.parts]).toEqual([HOLDING.id, "95"]);
    // Le second naît en direct, sans part : c'est au conseiller de dire.
    expect(corrigee.autresDetenteurs).toEqual([{ detenuPar: "", parts: "" }]);
  });

  it("95 % par la holding + 5 % en direct : le total lit 100 %", () => {
    const sci = societe({
      nom: "Boucher Immobilier", detenuPar: HOLDING.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "5" }],
    });
    render(<DetentionSociete societes={[HOLDING, sci]} rang={1} onChange={vi.fn()} />);

    expect(screen.getByRole("combobox", { name: "Détenteur 1 de Boucher Immobilier" }))
      .toHaveTextContent("Lefort Participations");
    expect(screen.getByRole("combobox", { name: "Détenteur 2 de Boucher Immobilier" }))
      .toHaveTextContent("En direct");
    expect(screen.getByText("Total détenu : 100 %")).toBeInTheDocument();
  });

  it("la part du second lien s'écrit dans son lien, pas dans le principal", () => {
    const sci = societe({
      nom: "Boucher Immobilier", detenuPar: HOLDING.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "" }],
    });
    const onChange = vi.fn();
    render(<DetentionSociete societes={[HOLDING, sci]} rang={1} onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("Part du détenteur 2 de Boucher Immobilier"), {
      target: { value: "5" },
    });
    const corrigee = onChange.mock.calls[0][0];
    expect(corrigee.parts).toBe("95");
    expect(corrigee.autresDetenteurs).toEqual([{ detenuPar: "", parts: "5" }]);
  });

  it("retirer le second lien le retire, et le principal reste", () => {
    const sci = societe({
      nom: "Boucher Immobilier", detenuPar: HOLDING.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "5" }],
    });
    const onChange = vi.fn();
    render(<DetentionSociete societes={[HOLDING, sci]} rang={1} onChange={onChange} />);

    fireEvent.click(screen.getByLabelText("Retirer le détenteur 2 de Boucher Immobilier"));
    const corrigee = onChange.mock.calls[0][0];
    expect([corrigee.detenuPar, corrigee.parts]).toEqual([HOLDING.id, "95"]);
    expect(corrigee.autresDetenteurs).toEqual([]);
  });

  it("un total au-delà de 100 % se voit, sans bloquer", () => {
    const sci = societe({
      nom: "Boucher Immobilier", detenuPar: HOLDING.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "10" }],
    });
    render(<DetentionSociete societes={[HOLDING, sci]} rang={1} onChange={vi.fn()} />);
    expect(screen.getByText("Total détenu : 105 %")).toHaveClass("text-destructive");
  });
});
