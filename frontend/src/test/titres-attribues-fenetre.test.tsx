/**
 * La fenêtre d'un titre attribué
 * (AGA, BSPCE) se quitte toujours. Un titre d'avant sans valeur se lit et se
 * referme par Échap sans rien écrire ; « Annuler » lui rend son état
 * d'ouverture ; une modification en cours ne se perd pas sur Échap.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { LignesTitresAttribues } from "@/components/crm/LignesTitresAttribues";
import type { TitreAttribue } from "@/pages/FicheClient";

const SANS_VALEUR: TitreAttribue = { id: "t1", type: "BSPCE", societe: "Berkshire", nombre: "", valeur: "", attribution: "personne1" };

function Banc({ onChange }: { onChange: (titres: TitreAttribue[]) => void }) {
  const [titres, setTitres] = useState([SANS_VALEUR]);
  const [ouvert, setOuvert] = useState<{ id: string; neuf: boolean; avant?: TitreAttribue } | null>(null);
  return (
    <LignesTitresAttribues
      titres={titres} societesPropres={null}
      onChange={(t) => { setTitres(t); onChange(t); }}
      ouvert={ouvert} surOuvrir={setOuvert} surFermer={() => setOuvert(null)}
    />
  );
}

const ouvrir = () => fireEvent.click(screen.getByRole("button", { name: /Ouvrir le détail/ }));
const fenetre = () => screen.getByRole("dialog");

describe("la fenêtre d'un titre attribué", () => {
  it("un titre d'avant sans valeur : Échap le referme, rien d'écrit", () => {
    const onChange = vi.fn();
    render(<Banc onChange={onChange} />);
    ouvrir();
    expect(within(fenetre()).getByRole("button", { name: "Enregistrer" })).toBeDisabled();
    fireEvent.keyDown(fenetre(), { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("modifié : Échap le garde ouvert, « Annuler » rend la société d'avant", () => {
    const onChange = vi.fn();
    render(<Banc onChange={onChange} />);
    ouvrir();
    fireEvent.change(within(fenetre()).getByLabelText("Société émettrice du titre 1"), { target: { value: "Markel" } });
    fireEvent.keyDown(fenetre(), { key: "Escape" });
    expect(fenetre()).toBeInTheDocument();
    fireEvent.click(within(fenetre()).getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onChange).toHaveBeenLastCalledWith([SANS_VALEUR]);
  });
});
