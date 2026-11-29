import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import ChampMotDePasse, { AccordConfirmation } from "@/components/commun/ChampMotDePasse";

describe("ChampMotDePasse", () => {
  it("l'œil affiche/masque sans changer la valeur", () => {
    render(<ChampMotDePasse id="mdp" value="Azerty-12" onChange={() => {}} autoComplete="new-password" />);
    const input = document.getElementById("mdp") as HTMLInputElement;
    expect(input).toHaveAttribute("type", "password");
    expect(input).toHaveValue("Azerty-12");

    const bouton = screen.getByRole("button", { name: "Afficher le mot de passe" });
    fireEvent.click(bouton);
    expect(input).toHaveAttribute("type", "text");
    expect(input).toHaveValue("Azerty-12");
    const boutonMasquer = screen.getByRole("button", { name: "Masquer le mot de passe" });
    expect(boutonMasquer).toBeInTheDocument();

    fireEvent.click(boutonMasquer);
    expect(input).toHaveAttribute("type", "password");
    expect(input).toHaveValue("Azerty-12");
    expect(screen.getByRole("button", { name: "Afficher le mot de passe" })).toBeInTheDocument();
  });
});

describe("AccordConfirmation", () => {
  it("confirmation vide : rien", () => {
    const { container } = render(<AccordConfirmation nouveau="Azerty-12" confirmation="" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("confirmation identique : « Identique au nouveau mot de passe », rempli", () => {
    render(<AccordConfirmation nouveau="Azerty-12" confirmation="Azerty-12" />);
    const ligne = screen.getByText("Identique au nouveau mot de passe").closest("li");
    expect(ligne).toHaveAttribute("data-rempli", "true");
  });

  it("confirmation différente : « Ne correspond pas au nouveau mot de passe », non rempli", () => {
    render(<AccordConfirmation nouveau="Azerty-12" confirmation="Azerty-1" />);
    const ligne = screen.getByText("Ne correspond pas au nouveau mot de passe").closest("li");
    expect(ligne).toHaveAttribute("data-rempli", "false");
  });
});
