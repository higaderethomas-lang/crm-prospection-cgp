/**
 * Poser une date de rendez-vous dans un test, via le sélecteur des quatre
 * écrans qui en posent une.
 *
 * La grille de la semaine remplace un `<input type="date">` d'une seule
 * ligne, et le geste qu'elle sert - lire ses trous, cliquer un créneau - est
 * justement celui qu'un
 * test doit reproduire. D'où cette aide plutôt qu'un raccourci qui
 * poserait la valeur en douce.
 */
import { fireEvent, screen } from "@testing-library/react";

/** Une case de la grille, reconnue à son libellé « ... à HH:MM ». */
function casesDeLaGrille(): HTMLElement[] {
  return screen
    .getAllByRole("button")
    .filter((bouton) =>
      / à \d\d:\d\d$/.test(bouton.getAttribute("aria-label") ?? ""),
    );
}

/**
 * Ouvre le sélecteur, se décale de `semaines` (négatif vers le passé, pour
 * les écrans qui consignent un rendez-vous déjà tenu) et clique le premier
 * créneau choisissable. Rend le jour et l'heure posés, en ISO, pour les
 * tests qui vérifient ce qui part à l'API.
 */
export function poserUneDate(semaines = 1): { jour: string; heure: string } {
  fireEvent.click(screen.getByRole("button", { name: /Choisir une date/ }));
  for (let reste = Math.abs(semaines); reste > 0; reste -= 1) {
    fireEvent.click(
      screen.getByLabelText(
        semaines > 0 ? "Semaine suivante" : "Semaine précédente",
      ),
    );
  }
  const [premiere] = casesDeLaGrille().filter(
    (bouton) => !bouton.hasAttribute("disabled"),
  );
  if (!premiere) throw new Error("Aucun créneau choisissable dans la grille.");
  fireEvent.click(premiere);
  return {
    jour: premiere.getAttribute("data-jour") as string,
    heure: premiere.getAttribute("data-heure") as string,
  };
}
