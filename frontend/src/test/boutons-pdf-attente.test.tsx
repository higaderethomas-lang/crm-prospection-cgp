/**
 * Ce qu'un bouton de document dit pendant qu'il rend.
 *
 * Les boutons se fermaient bien pendant la génération - c'est le verrou -
 * mais sans changer ni de libellé ni d'icône : le motif de la
 * fermeture n'était dit que par l'infobulle, qu'il faut survoler. Un rendu prend
 * 650 ms en conditions normales et plusieurs secondes sur un document chargé ;
 * un bouton fermé, muet et immobile se lit comme un bouton cassé.
 *
 * **Le libellé, lui, ne bouge pas.** Le libellé est le document, pas
 * l'action : le spinner dit l'attente, le mot dit ce qui
 * sort. Ce fichier tient les deux moitiés, parce que remplacer « Bilan
 * patrimonial » par « Génération… » serait la correction facile et la mauvaise.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BoutonPdf } from "@/components/commun/BoutonsPdf";

const TOUS = [["Bilan patrimonial"], ["Lettre de mission"]] as const;

describe("un bouton de document au repos", () => {
  it.each(TOUS)("« %s » est ouvert, sans spinner", (libelle) => {
    const { container } = render(<BoutonPdf libelle={libelle} onClick={vi.fn()} />);
    const bouton = screen.getByRole("button", { name: libelle });
    expect(bouton.hasAttribute("disabled")).toBe(false);
    expect(bouton.getAttribute("aria-busy")).toBeNull();
    expect(container.querySelector(".animate-spin")).toBeNull();
  });
});

describe("un bouton de document pendant le rendu", () => {
  it.each(TOUS)("« %s » tourne, reste fermé et garde son mot", (libelle) => {
    const { container } = render(<BoutonPdf libelle={libelle} onClick={vi.fn()} enCours />);
    // Le nom accessible ne change pas : c'est le document, pas l'action.
    const bouton = screen.getByRole("button", { name: libelle });
    expect(container.querySelector(".animate-spin")).toBeTruthy();
    expect(bouton.hasAttribute("disabled")).toBe(true);
    expect(bouton.getAttribute("aria-busy")).toBe("true");
  });

  it("`enCours` ferme le bouton même quand `disabled` n'est pas posé", () => {
    render(<BoutonPdf libelle="Bilan patrimonial" onClick={vi.fn()} enCours />);
    expect(
      screen.getByRole("button", { name: "Bilan patrimonial" }).hasAttribute("disabled"),
    ).toBe(true);
  });
});
