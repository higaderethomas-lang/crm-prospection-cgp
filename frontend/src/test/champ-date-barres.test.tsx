import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ChampDate, ChampDateIso } from "@/components/commun/ChampDate";
import { saisieDateEnCours } from "@/lib/date-locale";

describe("saisieDateEnCours", () => {
  it("pose les barres après le jour et après le mois", () => {
    expect(saisieDateEnCours("1")).toBe("1");
    expect(saisieDateEnCours("12")).toBe("12/");
    expect(saisieDateEnCours("12/0")).toBe("12/0");
    expect(saisieDateEnCours("120")).toBe("12/0");
    expect(saisieDateEnCours("1203")).toBe("12/03/");
    expect(saisieDateEnCours("12/03/19")).toBe("12/03/19");
    expect(saisieDateEnCours("12031985")).toBe("12/03/1985");
  });

  it("ignore les lettres et coupe à huit chiffres", () => {
    expect(saisieDateEnCours("12a03b1985999")).toBe("12/03/1985");
  });

  it("laisse reculer : la barre effacée ne revient pas", () => {
    expect(saisieDateEnCours("12", "12/")).toBe("12");
    expect(saisieDateEnCours("12/03", "12/03/")).toBe("12/03");
    expect(saisieDateEnCours("12/0", "12/03")).toBe("12/0");
  });

  it("accepte un collage de date complète avec ses barres", () => {
    expect(saisieDateEnCours("12/03/1985", "")).toBe("12/03/1985");
  });

  it("une année seule héritée (« 2010 ») se vide à la première frappe, seul ce qui est tapé reste", () => {
    // Taper « 1 » après l'année donnait « 20/10/1 ».
    expect(saisieDateEnCours("20101", "2010")).toBe("1");
    expect(saisieDateEnCours("12010", "2010")).toBe("1");
    expect(saisieDateEnCours("20110", "2010")).toBe("1");
    expect(saisieDateEnCours("201012", "2010")).toBe("12/");
    // Effacer vide le champ (« 201 » n'est pas un début de date) ; un collage par-dessus la remplace.
    expect(saisieDateEnCours("201", "2010")).toBe("");
    expect(saisieDateEnCours("12/03/1985", "2010")).toBe("12/03/1985");
    // Une date complète d'avant n'est pas concernée.
    expect(saisieDateEnCours("12/03/19851", "12/03/1985")).toBe("12/03/1985");
  });
});

function Hote({ depart = "" }: { depart?: string }) {
  const [v, setV] = useState(depart);
  return <ChampDate value={v} onChange={setV} aria-label="Date" />;
}

describe("ChampDate", () => {
  it("met les barres pendant la frappe et garde le gabarit en indication", () => {
    render(<Hote />);
    const champ = screen.getByLabelText("Date") as HTMLInputElement;
    expect(champ).toHaveAttribute("placeholder", "JJ/MM/AAAA");
    fireEvent.change(champ, { target: { value: "1" } });
    fireEvent.change(champ, { target: { value: "12" } });
    expect(champ.value).toBe("12/");
    fireEvent.change(champ, { target: { value: "12/0" } });
    fireEvent.change(champ, { target: { value: "12/03" } });
    expect(champ.value).toBe("12/03/");
  });
});

describe("ChampDate et les dates d'avant", () => {
  it("une date ISO déjà stockée s'affiche en JJ/MM/AAAA", () => {
    render(<ChampDate value="1980-05-12" onChange={() => {}} aria-label="Date" />);
    expect(screen.getByLabelText("Date")).toHaveValue("12/05/1980");
  });

  it("sur une année seule héritée, la frappe repart d'une date vide", () => {
    render(<Hote depart="2010" />);
    const champ = screen.getByLabelText("Date") as HTMLInputElement;
    expect(champ.value).toBe("2010");
    fireEvent.change(champ, { target: { value: "20101" } });
    expect(champ.value).toBe("1");
    fireEvent.change(champ, { target: { value: "12" } });
    expect(champ.value).toBe("12/");
  });
});

describe("ChampDateIso : le même champ pour une date stockée en ISO", () => {
  function HoteIso({ depart = "", min, max, surChange }: {
    depart?: string; min?: string; max?: string; surChange?: (v: string) => void;
  }) {
    const [v, setV] = useState(depart);
    return (
      <>
        <ChampDateIso value={v} min={min} max={max} aria-label="Date" onChange={(x) => { setV(x); surChange?.(x); }} />
        <output data-testid="stockee">{v}</output>
        <button type="button" onClick={() => setV("2024-01-31")}>Recharger</button>
      </>
    );
  }
  const champ = () => screen.getByLabelText("Date") as HTMLInputElement;
  const stockee = () => screen.getByTestId("stockee").textContent;

  it("aucun calendrier du navigateur : un champ texte au gabarit JJ/MM/AAAA", () => {
    render(<HoteIso />);
    expect(champ()).not.toHaveAttribute("type", "date");
    expect(champ()).toHaveAttribute("placeholder", "JJ/MM/AAAA");
  });

  it("une date ISO stockée s'affiche JJ/MM/AAAA ; la saisie complète repart en ISO", () => {
    const surChange = vi.fn();
    render(<HoteIso depart="2026-08-20" surChange={surChange} />);
    expect(champ().value).toBe("20/08/2026");
    fireEvent.change(champ(), { target: { value: "" } });
    expect(stockee()).toBe("");
    fireEvent.change(champ(), { target: { value: "0" } });
    fireEvent.change(champ(), { target: { value: "05" } });
    fireEvent.change(champ(), { target: { value: "05/0" } });
    fireEvent.change(champ(), { target: { value: "05/09" } });
    fireEvent.change(champ(), { target: { value: "05/09/2026" } });
    expect(champ().value).toBe("05/09/2026");
    expect(stockee()).toBe("2026-09-05");
    // Une saisie en cours ne part pas : seuls « » puis la date complète sont rendus.
    expect(surChange.mock.calls.map(([v]) => v)).toEqual(["", "2026-09-05"]);
  });

  it("une saisie laissée incomplète ne part pas et se signale en quittant le champ", () => {
    render(<HoteIso />);
    fireEvent.change(champ(), { target: { value: "12/05/26" } });
    expect(champ()).not.toHaveAttribute("aria-invalid");
    fireEvent.blur(champ());
    expect(stockee()).toBe("");
    expect(champ()).toHaveAttribute("aria-invalid", "true");
  });

  it("une date impossible ne part pas et se signale", () => {
    render(<HoteIso />);
    fireEvent.change(champ(), { target: { value: "31/02/2026" } });
    expect(stockee()).toBe("");
    expect(champ()).toHaveAttribute("aria-invalid", "true");
  });

  it("hors des bornes, la date part comme au champ natif, et se signale", () => {
    render(<HoteIso min="2026-01-01" max="2026-12-31" />);
    fireEvent.change(champ(), { target: { value: "31/12/2025" } });
    expect(stockee()).toBe("2025-12-31");
    expect(champ()).toHaveAttribute("aria-invalid", "true");
    fireEvent.change(champ(), { target: { value: "01/01/2026" } });
    expect(stockee()).toBe("2026-01-01");
    expect(champ()).not.toHaveAttribute("aria-invalid");
  });

  it("un collage ISO est lu ; une valeur rechargée remplace la saisie", () => {
    render(<HoteIso />);
    fireEvent.change(champ(), { target: { value: "2026-08-20" } });
    expect(champ().value).toBe("20/08/2026");
    expect(stockee()).toBe("2026-08-20");
    fireEvent.click(screen.getByRole("button", { name: "Recharger" }));
    expect(champ().value).toBe("31/01/2024");
  });
});
