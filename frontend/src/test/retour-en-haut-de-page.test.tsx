/**
 * Chaque changement de page repart du haut.
 *
 * Le navigateur conserve la position de défilement : en cliquant depuis le bas
 * d'une liste, on arrivait au milieu de l'écran suivant. Le comportement est
 * invisible tant qu'il marche et personne ne le remarque quand il casse, d'où
 * ce test.
 */
import { fireEvent, render } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import RetourEnHautDePage from "@/components/commun/RetourEnHautDePage";

const defiler = vi.fn();

function Page({ vers, libelle }: { vers: string; libelle: string }) {
  const naviguer = useNavigate();
  return (
    <button onClick={() => naviguer(vers)}>{libelle}</button>
  );
}

function afficher(depart: string) {
  return render(
    <MemoryRouter initialEntries={[depart]}>
      <RetourEnHautDePage />
      <Routes>
        <Route path="/liste" element={<Page vers="/fiche?onglet=2" libelle="ouvrir" />} />
        <Route path="/fiche" element={<Page vers="/fiche?onglet=3" libelle="filtrer" />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  defiler.mockReset();
  vi.stubGlobal("scrollTo", defiler);
});

describe("retour en haut de page", () => {
  it("remonte à l'ouverture d'une nouvelle page", () => {
    const { getByText } = afficher("/liste");
    defiler.mockReset();

    fireEvent.click(getByText("ouvrir"));

    expect(defiler).toHaveBeenCalledWith(
      expect.objectContaining({ top: 0, left: 0 }),
    );
  });

  it("ne remonte pas sur un simple changement de filtre", () => {
    // Un paramètre de recherche n'est pas une nouvelle page : remonter
    // arracherait le lecteur au milieu de sa liste.
    const { getByText } = afficher("/fiche?onglet=2");
    defiler.mockReset();

    fireEvent.click(getByText("filtrer"));

    expect(defiler).not.toHaveBeenCalled();
  });

  it("remonte aussi le cadre de l'application, qui défile à la place de la fenêtre", () => {
    /* La coque tient la hauteur de l'écran et seul son
       `main` défile (`AppLayout`) : remonter la fenêtre seule laisserait le
       lecteur au milieu de la page suivante. */
    const cadre = document.createElement("main");
    const defilerCadre = vi.fn();
    cadre.scrollTo = defilerCadre as unknown as typeof cadre.scrollTo;
    document.body.appendChild(cadre);
    try {
      const { getByText } = afficher("/liste");
      defilerCadre.mockReset();
      fireEvent.click(getByText("ouvrir"));
      expect(defilerCadre).toHaveBeenCalledWith(expect.objectContaining({ top: 0, left: 0 }));
    } finally {
      cadre.remove();
    }
  });
});
