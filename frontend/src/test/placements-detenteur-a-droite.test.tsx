/**
 * Où se choisit le détenteur d'un placement.
 *
 * Il était à droite de la ligne. Il passe à gauche, juste après le montant,
 * et non plus à l'extrême droite où le CGP oublie de le modifier. Dans la
 * fenêtre : type, montant, détenteur, établissement. Sur la ligne de résumé :
 * le nom, puis l'étiquette retenue, puis le montant.
 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BlocPlacements } from "@/components/crm/BlocPlacements";

const LIVRET = { type: "Livret A", etablissement: "Banque Exemple", encours: "1000", dateOuverture: "" };
const suit = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

function afficher(ouvert: { rang: number; neuf: boolean } | null) {
  render(
    <BlocPlacements
      bloc="disponibilites" icone={null} placements={[LIVRET]}
      ouvert={ouvert} enNombre={Number} classeLigne={() => ""}
      detenteur={() => <span>choix-du-detenteur</span>} etiquette={() => <span>etiquette-retenue</span>}
      surOuvrir={() => {}} surFermer={() => {}} surMaj={() => {}} surDupliquer={() => {}} surSupprimer={() => {}}
      surAjouter={() => {}} lectureSeule={false}
    />,
  );
}

describe("le détenteur juste après le montant", () => {
  it("dans la fenêtre : type, montant, détenteur, établissement", () => {
    afficher({ rang: 0, neuf: false });
    const type = screen.getByText("Type");
    const montant = screen.getByText("Montant");
    const detenteur = screen.getByText("choix-du-detenteur");
    const etablissement = screen.getByText("Établissement");
    expect(suit(type, montant)).toBe(true);
    expect(suit(montant, detenteur)).toBe(true);
    expect(suit(detenteur, etablissement)).toBe(true);
  });

  it("sur la ligne de résumé : le nom, l'étiquette retenue, puis le montant", () => {
    afficher(null);
    const ligne = screen.getByRole("button", { name: "Ouvrir le détail : Livret A" });
    const nom = screen.getByText("Livret A");
    const etiquette = screen.getByText("etiquette-retenue");
    expect(ligne.contains(etiquette)).toBe(true);
    expect(suit(nom, etiquette)).toBe(true);
    expect(suit(etiquette, within(ligne).getByText(/1\s?000/))).toBe(true);
  });
});
