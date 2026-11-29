import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import CriteresMotDePasse, { criteresManquants } from "@/components/commun/CriteresMotDePasse";

function etat(libelle: string | RegExp): string | null {
  return screen.getByText(libelle).closest("li")!.getAttribute("data-rempli");
}

describe("CriteresMotDePasse", () => {
  it("liste les critères, seule la minuscule cochée pour « azerty »", () => {
    render(<CriteresMotDePasse valeur="azerty" />);
    expect(etat("8 caractères minimum")).toBe("false");
    expect(etat("Une minuscule")).toBe("true");
    expect(etat("Une majuscule")).toBe("false");
    expect(etat("Un chiffre")).toBe("false");
    expect(etat(/^Un symbole/)).toBe("false");
    expect(screen.queryByText(/fuite/)).toBeNull();
  });

  it("coche les cinq critères mesurables pour « Azerty-12 »", () => {
    render(<CriteresMotDePasse valeur="Azerty-12" />);
    expect(screen.getAllByRole("listitem").filter((li) => li.getAttribute("data-rempli") === "true")).toHaveLength(5);
  });

  it("un accent ou une espace ne valent pas un symbole (ensemble de l'écran)", () => {
    render(<CriteresMotDePasse valeur="Azerty 12é" />);
    expect(etat(/^Un symbole/)).toBe("false");
  });
});

describe("les bornes du mot de passe", () => {
  it("l'antislash n'est pas un symbole", () => {
    render(<CriteresMotDePasse valeur={"Azerty12\\"} />);
    expect(etat(/^Un symbole/)).toBe("false");
    expect(screen.getByText(/^Un symbole/).textContent).not.toContain("\\");
  });

  it("au-delà de 72 octets UTF-8 (plafond du serveur), le plafond apparaît et manque", () => {
    // 4 caractères ASCII et 34 « é » = 72 octets : à la borne, accepté et le
    // critère reste caché.
    const borne = "Az-1" + "é".repeat(34);
    expect(new TextEncoder().encode(borne).length).toBe(72);
    expect(criteresManquants(borne)).toEqual([]);
    const { rerender } = render(<CriteresMotDePasse valeur={borne} />);
    expect(screen.queryByText(/72 caractères maximum/)).toBeNull();

    const trop = borne + "é";
    expect(criteresManquants(trop)).toEqual(["72 caractères maximum (un accent compte double)"]);
    rerender(<CriteresMotDePasse valeur={trop} />);
    expect(etat(/72 caractères maximum/)).toBe("false");
  });
});

describe("criteresManquants", () => {
  it("nomme ce qui manque, dans l'ordre de la liste", () => {
    expect(criteresManquants("azerty")).toEqual(["8 caractères minimum", "une majuscule", "un chiffre", "un symbole"]);
    expect(criteresManquants("Azerty-12")).toEqual([]);
  });
});
