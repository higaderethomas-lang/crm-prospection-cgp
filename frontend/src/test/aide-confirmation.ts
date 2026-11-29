/**
 * Toute corbeille de la fiche demande
 * confirmation, dans la fenêtre des actifs. Un test qui supprime
 * clique la corbeille, puis le bouton de cette fenêtre.
 */
import { fireEvent, screen, within } from "@testing-library/react";

export function confirmerSuppression(action = "Supprimer"): void {
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: action }));
}
