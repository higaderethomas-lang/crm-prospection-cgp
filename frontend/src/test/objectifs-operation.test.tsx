/**
 * Bloc 06, OBJECTIFS DE L'OPÉRATION : pas de cases à cocher, un seul geste
 * « Ajouter un objectif ». Un seul mécanisme de saisie, le même que la
 * personne physique : le tableau
 * `TableauObjectifs`, avec son horizon et son montant par ligne.
 *
 * Les cases (`objectifsContrat`) et le champ libre (`objectifAutre`)
 * quittent l'écran, pas le type de données : une fiche déjà cochée les
 * porte encore dans son JSONB, `reprendreDonnees` les reprend dans le
 * tableau (`bilan-entreprise-supports.test.tsx`).
 *
 * Aucun nom de personne : la carte ne parle que d'objectifs.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { ObjectifsOperation } from "@/components/societe/ObjectifsOperation";
import { donneesVierges, type DonneesSociete } from "@/components/societe/donnees";

function monter(surcharges: Partial<DonneesSociete> = {}) {
  const poser = vi.fn();
  const donnees: DonneesSociete = { ...donneesVierges(), ...surcharges };
  render(<ObjectifsOperation donnees={donnees} poser={poser} />);
  return poser;
}

describe("Les objectifs de l'opération, sans les cases", () => {
  it("ne montre plus la liste à cocher", () => {
    monter();
    expect(screen.queryByText("Valoriser une trésorerie structurellement excédentaire")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("ne montre plus le champ « Autre objectif »", () => {
    monter();
    expect(screen.queryByLabelText("Autre objectif")).toBeNull();
  });

  it("ne montre que le tableau, avec « Ajouter un objectif »", () => {
    monter();
    expect(screen.getByRole("button", { name: /Ajouter un objectif/ })).toBeTruthy();
  });

  it("le bouton pose une ligne dans objectifsOperation, comme la personne physique", () => {
    const poser = monter();
    fireEvent.click(screen.getByRole("button", { name: /Ajouter un objectif/ }));
    expect(poser).toHaveBeenCalledWith("objectifsOperation", [expect.objectContaining({ libelle: "", horizon: "", montant: "" })]);
  });

  it("le même « Ajouter » que la fiche personne, dans l'en-tête, et le même état vide", () => {
    monter();
    const ajouter = screen.getByRole("button", { name: "Ajouter un objectif" });
    expect(ajouter).toHaveTextContent(/^Ajouter$/);
    const titre = screen.getByText("Objectifs de l'opération");
    expect(titre.parentElement?.contains(ajouter)).toBe(true);
    expect(screen.getByText("Aucun objectif. Ajoutez ceux du client, avec leur horizon.")).toBeInTheDocument();
    expect(screen.queryByText("Aucun objectif retenu.")).toBeNull();
  });

  it("« Dans les mots du client » reste, à côté du tableau", () => {
    const poser = monter();
    fireEvent.change(
      screen.getByLabelText(
        "Dans les mots du client",
      ),
      { target: { value: "sécuriser la trésorerie" } },
    );
    expect(poser).toHaveBeenCalledWith("motsDuClient", "sécuriser la trésorerie");
  });
});
