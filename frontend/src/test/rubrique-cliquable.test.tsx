/**
 * `RubriqueCliquable` : le composant que six écrans montent, et qui n'avait
 * aucun test à lui.
 *
 * Il porte une règle générale : toute la rubrique est cliquable, et le bouton
 * vient par-dessus, partout. Une régression ici se voit sur six surfaces à la fois.
 *
 * CE QUE JSDOM PEUT ET NE PEUT PAS. Il n'implémente ni `pointer-events` ni le
 * hit testing : la moitié « le clic traverse le contenu jusqu'au fond » ne se
 * mesure pas ici, elle se vérifie au navigateur. Ce qui SE mesure, et qui est
 * exactement ce qui a cassé : les classes qui portent la règle, le nom
 * accessible du fond, et le fait que les boutons du contenu réactivent leurs
 * propres événements.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { RubriqueCliquable } from "@/components/commun/RubriqueCliquable";

function rendre(onOuvrir = vi.fn(), onTelecharger = vi.fn()) {
  render(
    <RubriqueCliquable
      onOuvrir={onOuvrir}
      libelleOuvrir="Ouvrir le rapport d'adéquation"
      className="rubrique-conformite"
    >
      <span className="rubrique-nom">Rapport d'adéquation</span>
      <button type="button" onClick={onTelecharger}>Télécharger</button>
    </RubriqueCliquable>,
  );
  return { onOuvrir, onTelecharger };
}

describe("RubriqueCliquable", () => {
  it("le fond porte un curseur qui invite au clic", () => {
    /** Mesuré `cursor: auto` sur des lignes de la conformité. Un `<button>` rend `cursor: default`
     *  dans tous les navigateurs et Tailwind ne le change pas. La rubrique se
     *  soulignait au survol du nom, mais rien n'invitait au clic AVANT de
     *  survoler - et le fond couvre toute la bande, y compris là où il n'y a
     *  pas de texte à souligner. */
    rendre();
    const fond = screen.getByRole("button", { name: "Ouvrir le rapport d'adéquation" });
    expect(fond.className).toContain("cursor-pointer");
  });

  it("le fond couvre toute la rubrique et porte son nom accessible", () => {
    rendre();
    const fond = screen.getByRole("button", { name: "Ouvrir le rapport d'adéquation" });
    expect(fond.className).toContain("absolute");
    expect(fond.className).toContain("inset-0");
  });

  it("cliquer la rubrique ouvre, cliquer le bouton du contenu ne fait que lui", () => {
    const { onOuvrir, onTelecharger } = rendre();

    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le rapport d'adéquation" }));
    expect(onOuvrir).toHaveBeenCalledTimes(1);
    expect(onTelecharger).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Télécharger" }));
    expect(onTelecharger).toHaveBeenCalledTimes(1);
    // Le geste du contenu ne déclenche pas l'ouverture : c'est toute la
    // raison d'être de la superposition.
    expect(onOuvrir).toHaveBeenCalledTimes(1);
  });

  it("le contenu laisse passer le clic, ses éléments interactifs le reprennent", () => {
    /* La règle vit dans des classes Tailwind arbitraires, seule forme que
       jsdom expose ici. Les nommer les rend modifiables en connaissance de
       cause plutôt que par mégarde. */
    rendre();
    const contenu = screen.getByText("Rapport d'adéquation").parentElement as HTMLElement;
    expect(contenu.className).toContain("pointer-events-none");
    for (const balise of ["a", "button", "input", "select"]) {
      expect(contenu.className).toContain(`[&_${balise}]:pointer-events-auto`);
    }
    expect(contenu.className).toContain("[&_[data-interactif]]:pointer-events-auto");
  });
});
