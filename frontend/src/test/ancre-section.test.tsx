/**
 * L'ancre d'URL suit la navigation.
 *
 * Une fiche à onglets qui lirait `#section` au montage seulement ne
 * suivrait pas un renvoi d'un onglet vers un autre, posé sur la fiche
 * elle-même : la ligne « le questionnaire de risque se remplit au parcours
 * commercial » ne pourrait pas y mener.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";

import { useAncreSection } from "@/hooks/useAncreSection";
import { sectionDepuisAncre } from "@/pages/FicheClient";

function Fiche({ recu }: { recu: (section: string) => void }) {
  const naviguer = useNavigate();
  useAncreSection(sectionDepuisAncre, recu);
  return (
    <button type="button" onClick={() => naviguer({ hash: "#journal" })}>
      Renvoi
    </button>
  );
}

function monter(entree: string) {
  const recu = vi.fn();
  render(
    <MemoryRouter initialEntries={[entree]}>
      <Fiche recu={recu} />
    </MemoryRouter>,
  );
  return recu;
}

describe("useAncreSection", () => {
  it("ouvre la section que l'ancre désigne au montage", () => {
    expect(monter("/client/p1/fiche#conformite-client"))
      .toHaveBeenCalledWith("conformite-client");
  });

  it("un renvoi posé sur la fiche ouvre la section visée", () => {
    const recu = monter("/client/p1/fiche#conformite-client");
    fireEvent.click(screen.getByRole("button", { name: "Renvoi" }));
    expect(recu).toHaveBeenLastCalledWith("journal");
  });

  it("le MÊME renvoi cliqué deux fois marche les deux fois", () => {
    /** Entre les deux, le conseiller a changé d'onglet à la main : l'ancre
     *  n'a pas bougé, la navigation si (`location.key`). Sans elle, le
     *  second clic serait mort. */
    const recu = monter("/client/p1/fiche");
    fireEvent.click(screen.getByRole("button", { name: "Renvoi" }));
    fireEvent.click(screen.getByRole("button", { name: "Renvoi" }));
    expect(recu.mock.calls.filter(([s]) => s === "journal")).toHaveLength(2);
  });

  it("une ancre inconnue ne choisit rien : la section courante reste", () => {
    expect(monter("/client/p1/fiche#inexistant")).not.toHaveBeenCalled();
  });

  /** POURQUOI `allerASection` pose l'état lui-même.
   *
   *  Les deux ATELIERS (bilan patrimonial, DER) ne sont pas des entrées de
   *  menu : `sectionDepuisAncre` rend donc `null` sur leur ancre, par la règle
   *  ci-dessus. Un `allerASection` qui n'écrirait que le hash compterait sur
   *  ce hook pour appliquer la section - le hash passerait bien à
   *  `#bilan-document`, et l'écran resterait sur la Conformité client
   *  (« Générer » sur la ligne du bilan ne mènerait nulle part).
   *
   *  Le hook garde son comportement (une ancre inconnue ne choisit rien) ;
   *  c'est la fiche qui pose l'état, en plus de l'URL. */
  it("les ancres d'ATELIER ne se résolvent pas : la fiche doit poser l'état", () => {
    expect(sectionDepuisAncre("#bilan-document")).toBeNull();
    expect(sectionDepuisAncre("#der-document")).toBeNull();
  });
});
