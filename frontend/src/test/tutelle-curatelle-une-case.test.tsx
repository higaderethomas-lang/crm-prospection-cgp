import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { defaultPersonne, PersonneForm, type PersonneData } from "@/pages/FicheClient";

function Hote({ depart }: { depart?: Partial<PersonneData> }) {
  const [person, setPerson] = useState<PersonneData>({ ...defaultPersonne, ...depart });
  return (
    <>
      <PersonneForm
        person={person}
        setPerson={(champ, valeur) => setPerson((p) => ({ ...p, [champ]: valeur }))}
      />
      <output data-testid="etat">{JSON.stringify({ t: person.sousTutelle, c: person.sousCuratelle, h: person.habilitationFamiliale })}</output>
    </>
  );
}

const caseTutelle = () => screen.getByRole("checkbox", { name: "Tutelle / curatelle" });

describe("une seule case « Tutelle / curatelle »", () => {
  it("se coche sur la clé de la garde de signature et se décoche pour toutes", () => {
    render(<Hote />);
    expect(caseTutelle()).not.toBeChecked();
    fireEvent.click(caseTutelle());
    expect(screen.getByTestId("etat")).toHaveTextContent('"t":true');
    fireEvent.click(caseTutelle());
    expect(screen.getByTestId("etat")).toHaveTextContent('{"t":false,"c":false,"h":false}');
  });

  it("est cochée sur une fiche d'avant qui ne portait que la curatelle, et la décoche entièrement", () => {
    render(<Hote depart={{ sousCuratelle: true }} />);
    expect(caseTutelle()).toBeChecked();
    fireEvent.click(caseTutelle());
    expect(screen.getByTestId("etat")).toHaveTextContent('{"t":false,"c":false,"h":false}');
  });
});
