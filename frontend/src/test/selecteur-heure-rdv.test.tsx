/**
 * SelecteurHeureRdv : deux listes cote a cote (heure 7h-21h, minute
 * par pas de 10), remplace l'input natif type="time" dans les modales de
 * RDV (mal présenté, sans le style shadcn/ui du reste de l'écran).
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

import { SelecteurHeureRdv } from "@/components/crm/SelecteurHeureRdv";

describe("SelecteurHeureRdv", () => {
  it("par défaut, deux listes vides et aucun bouton d'effacement", () => {
    render(<SelecteurHeureRdv value="" onChange={vi.fn()} />);

    expect(screen.getByRole("combobox", { name: "Heure" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Minute" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Effacer/ })).not.toBeInTheDocument();
  });

  it("une valeur pré-remplie affiche l'heure et la minute, et le bouton d'effacement", () => {
    render(<SelecteurHeureRdv value="14:30" onChange={vi.fn()} />);

    expect(screen.getByRole("combobox", { name: "Heure" })).toHaveTextContent("14");
    expect(screen.getByRole("combobox", { name: "Minute" })).toHaveTextContent("30");
    expect(screen.getByRole("button", { name: /Effacer/ })).toBeInTheDocument();
  });

  it("une valeur hors grille s'affiche par un item de repli, jamais une case vide", () => {
    // Heure saisie du temps de l'input natif, ou posée par l'API : elle
    // doit se LIRE.
    render(<SelecteurHeureRdv value="06:45" onChange={vi.fn()} />);

    expect(screen.getByRole("combobox", { name: "Heure" })).toHaveTextContent("06");
    expect(screen.getByRole("combobox", { name: "Minute" })).toHaveTextContent("45");
  });

  it("choisir une heure seule complète la minute à 00", async () => {
    const onChange = vi.fn();
    render(<SelecteurHeureRdv value="" onChange={onChange} />);

    fireEvent.keyDown(screen.getByRole("combobox", { name: "Heure" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "09 h" }));

    expect(onChange).toHaveBeenCalledWith("09:00");
  });

  it("choisir une heure quand une minute est déjà valorisée garde la minute", async () => {
    const onChange = vi.fn();
    render(<SelecteurHeureRdv value="07:45" onChange={onChange} />);

    fireEvent.keyDown(screen.getByRole("combobox", { name: "Heure" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "09 h" }));

    expect(onChange).toHaveBeenCalledWith("09:45");
  });

  it("choisir une minute quand l'heure est vide retombe sur la première heure de la plage", async () => {
    const onChange = vi.fn();
    render(<SelecteurHeureRdv value="" onChange={onChange} />);

    fireEvent.keyDown(screen.getByRole("combobox", { name: "Minute" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "30" }));

    expect(onChange).toHaveBeenCalledWith("07:30");
  });

  it("le bouton Effacer vide la valeur", () => {
    const onChange = vi.fn();
    render(<SelecteurHeureRdv value="14:30" onChange={onChange} />);

    fireEvent.click(screen.getByRole("button", { name: /Effacer/ }));

    expect(onChange).toHaveBeenCalledWith("");
  });
});
