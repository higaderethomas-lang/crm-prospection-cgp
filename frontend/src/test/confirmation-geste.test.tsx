/**
 * La confirmation commune d'un geste qui ne se défait pas : le bouton passé
 * en enfant ouvre la fenêtre, rien ne part avant le clic sur le verbe,
 * « Annuler » referme sans rien faire.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { ConfirmationGeste } from "@/components/commun/ConfirmationGeste";

function rendre(onConfirmer = vi.fn()) {
  render(
    <ConfirmationGeste
      titre="Supprimer la notice ?"
      description="Le fichier est détruit au stockage."
      action="Supprimer"
      onConfirmer={onConfirmer}
    >
      <button type="button">Poubelle</button>
    </ConfirmationGeste>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Poubelle" }));
  return onConfirmer;
}

describe("ConfirmationGeste", () => {
  it("le verbe exécute le geste", () => {
    const onConfirmer = rendre();
    expect(onConfirmer).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Le fichier est détruit au stockage.");
    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    expect(onConfirmer).toHaveBeenCalledTimes(1);
  });

  it("« Annuler » referme sans rien faire", () => {
    const onConfirmer = rendre();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(onConfirmer).not.toHaveBeenCalled();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });
});
