/**
 * Le composant commun des barres par personne.
 */
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";

import { BarresParPersonne } from "@/components/crm/BarresParPersonne";
import { repartitionParPersonne } from "@/lib/repartition-par-personne";

const texte = (noeud: Element) => (noeud.textContent ?? "").replace(/[\u202f\xa0]/g, " ");

describe("BarresParPersonne", () => {
  it("une ligne par détenteur : nom, barre, %, montant, unité", () => {
    const repartition = repartitionParPersonne(
      [{ cle: "a", libelle: "Romy", toujours: true }, { cle: "b", libelle: "Jean", toujours: true }],
      [{ cle: "a", montant: 60_000 }, { cle: "b", montant: 40_000 }],
    );
    render(<BarresParPersonne repartition={repartition} titre="Répartition par personne" unite="/an" />);
    const lignes = within(screen.getByRole("list", { name: "Répartition par personne" })).getAllByRole("listitem");
    expect(lignes.map(texte)).toEqual(["Romy60 %60 000 €/an", "Jean40 %40 000 €/an"]);
    expect(screen.getAllByTestId("barre").map((b) => (b as HTMLElement).style.width)).toEqual(["60%", "40%"]);
  });

  it("un total négatif : « - » à la place des pourcentages, le montant négatif se distingue", () => {
    const repartition = repartitionParPersonne(
      [{ cle: "a", libelle: "Romy", toujours: true }, { cle: "b", libelle: "Jean", toujours: true }],
      [{ cle: "a", montant: 10_000 }, { cle: "b", montant: -30_000 }],
    );
    render(<BarresParPersonne repartition={repartition} titre="Répartition par détenteur" />);
    const lignes = screen.getAllByTestId("ligne-barre");
    expect(lignes.map(texte)).toEqual(["Romy-10 000 €", "Jean--30 000 €"]);
    expect(lignes[1].innerHTML).toContain("marque-destructive-texte");
    expect(lignes[0].innerHTML).not.toContain("marque-destructive-texte");
  });
});
