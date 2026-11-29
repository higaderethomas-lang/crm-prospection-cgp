/**
 * L'orbe d'attente : le texte porte le sens, l'orbe est
 * une image ; l'état choisi arrive à la librairie ; trois tailles, trois
 * formes. La librairie est remplacée par un canvas inerte (`setup.ts`).
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OrbeAttente } from "@/components/commun/OrbeAttente";

describe("OrbeAttente", () => {
  it("un bloc (64) : libellé et détail lisibles, l'orbe cachée aux lecteurs d'écran", () => {
    render(<OrbeAttente etat="listening" libelle="Transcription de l'enregistrement…" detail="42 min" />);
    const statut = screen.getByRole("status");
    expect(statut).toHaveTextContent("Transcription de l'enregistrement…");
    expect(statut).toHaveTextContent("42 min");
    const orbe = screen.getByTestId("orbe-attente");
    expect(orbe).toHaveAttribute("data-etat", "listening");
    expect(orbe).toHaveAttribute("data-taille", "64");
    expect(orbe).toHaveAttribute("aria-hidden", "true");
    // Pas de couleur lisible sous jsdom : la librairie garde son encre.
    expect(orbe).not.toHaveAttribute("data-encre");
  });

  it("une ligne (20) : l'orbe en tête, le libellé à côté, pas de détail", () => {
    render(<OrbeAttente etat="connecting" taille={20} libelle="Envoi aux 2 signataires…" detail="ignoré" />);
    const statut = screen.getByRole("status");
    expect(statut).toHaveTextContent("Envoi aux 2 signataires…");
    expect(statut).not.toHaveTextContent("ignoré");
    expect(screen.getByTestId("orbe-attente")).toHaveAttribute("data-taille", "20");
  });

  it("une zone (32) : orbe à gauche, libellé et détail à droite", () => {
    render(<OrbeAttente etat="searching" taille={32} libelle="Lecture des documents…" detail="Un à trois PDF" />);
    expect(screen.getByRole("status")).toHaveTextContent("Lecture des documents…Un à trois PDF");
    expect(screen.getByTestId("orbe-attente")).toHaveAttribute("data-etat", "searching");
  });

  it("l'encre suit la couleur du texte du conteneur quand elle est lisible", () => {
    const { container } = render(
      <div style={{ color: "rgb(23, 54, 48)" }}>
        <OrbeAttente etat="composing" libelle="Rédaction…" />
      </div>,
    );
    // Le conteneur de l'orbe hérite la couleur ; jsdom la calcule en rgb().
    expect(container.querySelector("[data-encre]")).toHaveAttribute("data-encre", "rgb(23, 54, 48)");
  });
});
