/**
 * Un champ commentaire libre sur le tableau de bord de synthèse, pour préparer
 * le prochain rendez-vous. Il n'a plus de mode confidentiel : il ne se masque
 * plus.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CommentaireBloc } from "@/components/crm/CommentaireBloc";

describe("CommentaireBloc", () => {
  it("affiche le commentaire et l'écrit", () => {
    const maj = vi.fn();
    render(<CommentaireBloc valeur="Relancer sur le PER" surMaj={maj} libelle="Commentaire pour le prochain rendez-vous" />);
    const zone = screen.getByLabelText("Commentaire pour le prochain rendez-vous");
    expect(zone).toHaveValue("Relancer sur le PER");
    fireEvent.change(zone, { target: { value: "Relancer sur le PER et la prévoyance" } });
    expect(maj).toHaveBeenCalledWith("Relancer sur le PER et la prévoyance");
  });

  it("libellé « Commentaire » par défaut", () => {
    render(<CommentaireBloc valeur="" surMaj={() => undefined} />);
    expect(screen.getByLabelText("Commentaire")).toBeInTheDocument();
  });

  /* Plus de mode confidentiel : le commentaire ne se masque plus. */
  it("toujours affiché : plus de masque", () => {
    render(<CommentaireBloc valeur="note interne" surMaj={() => undefined} />);
    expect(screen.getByDisplayValue("note interne")).toBeInTheDocument();
  });
});
