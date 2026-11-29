/**
 * Le champ décimal à la française (`commun/ChampDecimal`) : ce que les `<input type="number">` de l'application lisaient
 * mal sous un clavier français.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import ChampDecimal from "@/components/commun/ChampDecimal";

function CasePilotee({ initial = "" }: { initial?: string }) {
  const [valeur, setValeur] = useState(initial);
  return (
    <>
      <ChampDecimal aria-label="Taux" value={valeur} onChange={setValeur} />
      <span data-testid="recu">{valeur}</span>
    </>
  );
}

const champ = () => screen.getByLabelText("Taux") as HTMLInputElement;
const recu = () => screen.getByTestId("recu").textContent;

describe("ChampDecimal", () => {
  it("lit la virgule et rend au parent le texte au point", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "2,5" } });
    expect(recu()).toBe("2.5");
    expect(Number(recu())).toBe(2.5);
    // La frappe reste celle du clavier tant qu'on édite.
    expect(champ().value).toBe("2,5");
  });

  it("garde une virgule pendante sous les doigts", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "0," } });
    expect(champ().value).toBe("0,");
  });

  it("écrit la valeur du parent à la française au repos", () => {
    render(<CasePilotee initial="0.85" />);
    expect(champ().value).toBe("0,85");
    fireEvent.change(champ(), { target: { value: "1.5" } });
    fireEvent.blur(champ());
    expect(champ().value).toBe("1,5");
  });

  it("ne laisse pas entrer une lettre, comme le champ numérique", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "2a,5" } });
    expect(champ().value).toBe("2,5");
    expect(recu()).toBe("2.5");
  });

  // Sur un champ en euros, « 1.000.000 » rendait NaN, envoyé
  // nul : l'enveloppe redevenait inconnue sans un mot.
  it("retire les milliers ponctuels, comme la case d'un montant", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "1.000.000" } });
    expect(recu()).toBe("1000000");
    fireEvent.change(champ(), { target: { value: "1.234,56" } });
    expect(recu()).toBe("1234.56");
    fireEvent.change(champ(), { target: { value: "1,125" } });
    expect(recu()).toBe("1.125");
  });

  it("rend un texte vide sur une frappe qui n'est pas encore un nombre", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "-" } });
    expect(recu()).toBe("");
  });

  it("une case vidée rend un texte vide", () => {
    render(<CasePilotee initial="3" />);
    fireEvent.change(champ(), { target: { value: "" } });
    expect(recu()).toBe("");
  });
});
