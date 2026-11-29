/**
 * Légende des pastilles sous le kanban, devenue sélecteur : un clic sur un palier ne garde que ses cartes, un second
 * clic sur le même rend tout le pipe.
 */
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { LegendeTailleDossier } from "@/components/crm/ProspectCard";
import { filtrerParPalier, sommePotentiels, type PalierDossier } from "@/lib/pipe";

function carte(id: string, pu: number, pp: number, ps: number) {
  return { id, potentiel: { montant_pu: pu, montant_pp_annualise: pp, montant_ps: ps, prime_annuelle_ht: 0 } };
}

const CARTES = [
  carte("tres-gros", 6_000_000, 0, 0),
  carte("gros", 1_500_000, 0, 0),
  // PU + PS ferait 1,2 M€ : seule la PU compte.
  carte("moyen", 400_000, 0, 800_000),
  carte("petit", 20_000, 0, 0),
  carte("pp-seule", 0, 6_000, 0),
  carte("vide", 0, 0, 0),
];

describe("filtrerParPalier", () => {
  it("sans palier choisi, toutes les cartes, même sans business", () => {
    expect(filtrerParPalier(CARTES, null).map(c => c.id)).toEqual(["tres-gros", "gros", "moyen", "petit", "pp-seule", "vide"]);
  });

  it("un palier ne garde que ses cartes, au palier de la pastille", () => {
    expect(filtrerParPalier(CARTES, "tres_gros").map(c => c.id)).toEqual(["tres-gros"]);
    expect(filtrerParPalier(CARTES, "gros").map(c => c.id)).toEqual(["gros"]);
    expect(filtrerParPalier(CARTES, "moyen").map(c => c.id)).toEqual(["moyen"]);
    // La PP seule porte la pastille du petit palier : elle suit son filtre.
    expect(filtrerParPalier(CARTES, "petit").map(c => c.id)).toEqual(["petit", "pp-seule"]);
  });

  it("à la frontière, le palier du montant affiché", () => {
    // 99 600 s'écrit 100K€, 999 600 s'écrit 1M€, 4 960 000 s'écrit 5M€.
    expect(filtrerParPalier([carte("a", 99_600, 0, 0)], "moyen").map(c => c.id)).toEqual(["a"]);
    expect(filtrerParPalier([carte("b", 999_600, 0, 0)], "gros").map(c => c.id)).toEqual(["b"]);
    expect(filtrerParPalier([carte("c", 4_960_000, 0, 0)], "tres_gros").map(c => c.id)).toEqual(["c"]);
  });
});

describe("sommePotentiels", () => {
  it("additionne PU, PP et PS des cartes retenues", () => {
    const t = sommePotentiels(filtrerParPalier(CARTES, "petit"));
    expect(t).toMatchObject({ montant_pu: 20_000, montant_pp_annualise: 6_000, montant_ps: 0 });
  });
});

function LegendePilotee() {
  const [palier, setPalier] = useState<PalierDossier | null>(null);
  return (
    <>
      <LegendeTailleDossier selection={palier} onSelection={setPalier} />
      <output data-testid="palier">{palier ?? "tous"}</output>
    </>
  );
}

describe("LegendeTailleDossier, sélecteur", () => {
  it("un clic choisit le palier, un second clic sur le même rend tout", () => {
    render(<LegendePilotee />);
    const gros = screen.getByRole("button", { name: /5\sM€ et \+/ });
    expect(gros).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(gros);
    expect(screen.getByTestId("palier")).toHaveTextContent("gros");
    expect(gros).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(gros);
    expect(screen.getByTestId("palier")).toHaveTextContent("tous");
    expect(gros).toHaveAttribute("aria-pressed", "false");
  });

  it("un autre palier remplace le premier, les non choisis s'atténuent", () => {
    render(<LegendePilotee />);
    fireEvent.click(screen.getByRole("button", { name: /5\sM€ et \+/ }));
    fireEvent.click(screen.getByRole("button", { name: /moins de 100\sk€/ }));
    expect(screen.getByTestId("palier")).toHaveTextContent("petit");
    expect(screen.getByRole("button", { name: /5\sM€ et \+/ })).toHaveClass("opacity-50");
    expect(screen.getByRole("button", { name: /100\sk€ à 1\sM€/ })).toHaveClass("opacity-50");
    expect(screen.getByRole("button", { name: /moins de 100\sk€/ })).not.toHaveClass("opacity-50");
  });

  it("les quatre pastilles forment un groupe nommé par la légende", () => {
    render(<LegendePilotee />);
    const groupe = screen.getByRole("group", { name: "Taille du dossier (PU) :" });
    expect([...groupe.querySelectorAll("button")].map(b => b.textContent)).toEqual([
      "5\u00A0M€ et +", "1\u00A0M€ à 5\u00A0M€", "100\u00A0k€ à 1\u00A0M€", "moins de 100\u00A0k€",
    ]);
  });
});
