/**
 * Patrimoine professionnel : pas d'exemples grisés sur l'activité, la nature
 * et la forme ; la
 *         forme juridique se choisit dans un menu (EI, Micro-entreprise, EURL,
 *         SASU, SARL, SAS, SA, SNC, Sociétés civiles, Autre), « Autre » ouvre
 *         un champ libre. Une valeur déjà saisie hors liste se lit « Autre »
 *         et son texte.
 * Fiche société, « Objectifs de l'opération » : champs vierges.
 *
 * Roster fictif : sociétés Bellerive Gestion et Garnier Industrie.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { ChampFormeJuridique } from "@/components/societe/ChampFormeJuridique";
import { AuditSociete } from "@/components/crm/AuditSociete";
import { ObjectifsEntreprise } from "@/components/societe/ObjectifsEntreprise";
import { lireFormeJuridique } from "@/lib/forme-juridique";
import { societeVierge } from "@/pages/FicheClient";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ecrireAuditSociete: vi.fn(async () => ({ dirigeant_id: "d1", champs: {} })),
}));

const MENU = [
  "EI", "Micro-entreprise", "EURL", "SASU", "SARL", "SAS", "SA", "SNC", "Sociétés civiles", "Autre",
];

/** Radix ouvre au clavier, jamais sur un `click` synthétique en jsdom. */
async function choisir(declencheur: HTMLElement, option: string) {
  fireEvent.keyDown(declencheur, { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: option }));
}

describe("la forme juridique lue pour le menu", () => {
  it("rien, une forme de la liste (casse ignorée), « Autre », une valeur hors liste", () => {
    expect(lireFormeJuridique(undefined)).toEqual({ choix: "", precision: null });
    expect(lireFormeJuridique("  ")).toEqual({ choix: "", precision: null });
    expect(lireFormeJuridique("SAS")).toEqual({ choix: "SAS", precision: null });
    expect(lireFormeJuridique("sarl")).toEqual({ choix: "SARL", precision: null });
    expect(lireFormeJuridique("SELARL")).toEqual({ choix: "Autre", precision: "SELARL" });
  });

  it("« Autre » choisi garde le champ libre ouvert, même sur un texte de la liste", () => {
    expect(lireFormeJuridique("SA", true)).toEqual({ choix: "Autre", precision: "SA" });
    expect(lireFormeJuridique("", true)).toEqual({ choix: "Autre", precision: "" });
  });

});

describe("le menu « Forme juridique »", () => {
  it("propose les dix choix dans leur ordre, sans texte de remplacement ni saisie libre", async () => {
    render(<ChampFormeJuridique value="" onChange={vi.fn()} nom="Bellerive Gestion" />);
    const menu = screen.getByRole("combobox", { name: "Forme juridique de Bellerive Gestion" });
    expect(menu.textContent?.trim()).toBe("");
    expect(document.querySelector("datalist")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    fireEvent.keyDown(menu, { key: "Enter" });
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(MENU);
  });

  it("une forme de la liste s'enregistre telle quelle", async () => {
    const onChange = vi.fn();
    render(<ChampFormeJuridique value="" onChange={onChange} nom="Bellerive Gestion" />);
    await choisir(screen.getByRole("combobox", { name: "Forme juridique de Bellerive Gestion" }), "SASU");
    expect(onChange).toHaveBeenLastCalledWith("SASU");
  });

  it("« Autre » ouvre un champ libre vierge, sans stocker le mot « Autre », et le texte tapé s'enregistre", async () => {
    const onChange = vi.fn();
    const { rerender } = render(<ChampFormeJuridique value="SAS" onChange={onChange} nom="Bellerive Gestion" />);
    await choisir(screen.getByRole("combobox", { name: "Forme juridique de Bellerive Gestion" }), "Autre");
    expect(onChange).toHaveBeenLastCalledWith("");
    rerender(<ChampFormeJuridique value="" onChange={onChange} nom="Bellerive Gestion" />);
    const libre = screen.getByRole("textbox", { name: "Autre forme juridique de Bellerive Gestion" }) as HTMLInputElement;
    expect(libre.value).toBe("");
    expect(libre.placeholder).toBe("");
    fireEvent.change(libre, { target: { value: "SA" } });
    expect(onChange).toHaveBeenLastCalledWith("SA");
    // Taper « SA » ne bascule pas le menu sur SA sous les doigts.
    rerender(<ChampFormeJuridique value="SA" onChange={onChange} nom="Bellerive Gestion" />);
    expect(screen.getByRole("textbox", { name: "Autre forme juridique de Bellerive Gestion" })).toBeTruthy();
  });

  it("une valeur rechargée hors liste se corrige sans que le menu bascule sous les doigts", () => {
    const onChange = vi.fn();
    const { rerender } = render(<ChampFormeJuridique value="SELARL" onChange={onChange} nom="Garnier Industrie" />);
    const libre = () => screen.getByRole("textbox", { name: "Autre forme juridique de Garnier Industrie" }) as HTMLInputElement;
    fireEvent.change(libre(), { target: { value: "EI" } });
    expect(onChange).toHaveBeenLastCalledWith("EI");
    rerender(<ChampFormeJuridique value="EI" onChange={onChange} nom="Garnier Industrie" />);
    fireEvent.change(libre(), { target: { value: "EIRL" } });
    rerender(<ChampFormeJuridique value="EIRL" onChange={onChange} nom="Garnier Industrie" />);
    expect(libre().value).toBe("EIRL");
    expect(screen.getByRole("combobox", { name: "Forme juridique de Garnier Industrie" }).textContent).toContain("Autre");
  });

  it("une valeur déjà saisie hors liste se lit « Autre » et son texte, sans être réécrite", () => {
    const onChange = vi.fn();
    render(<ChampFormeJuridique value="SELARL" onChange={onChange} nom="Garnier Industrie" />);
    expect(screen.getByRole("combobox", { name: "Forme juridique de Garnier Industrie" }).textContent).toContain("Autre");
    expect((screen.getByRole("textbox", { name: "Autre forme juridique de Garnier Industrie" }) as HTMLInputElement).value)
      .toBe("SELARL");
    expect(onChange).not.toHaveBeenCalled();
  });

  it("revenir à une forme de la liste referme le champ libre", async () => {
    const onChange = vi.fn();
    render(<ChampFormeJuridique value="SELARL" onChange={onChange} nom="Garnier Industrie" />);
    await choisir(screen.getByRole("combobox", { name: "Forme juridique de Garnier Industrie" }), "SARL");
    expect(onChange).toHaveBeenLastCalledWith("SARL");
  });
});

describe("la carte de la société, sans exemples grisés", () => {
  it("activité, nature et forme s'ouvrent vierges", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuditSociete societe={{ ...societeVierge(), nom: "Bellerive Gestion" }} onChange={vi.fn()} toujoursOuvert />
      </QueryClientProvider>,
    );
    const activite = screen.getByLabelText("Activité de Bellerive Gestion") as HTMLInputElement;
    expect(activite.placeholder).toBe("");
    expect(screen.getByRole("combobox", { name: "Nature réelle de Bellerive Gestion" }).textContent?.trim()).toBe("");
    expect(screen.queryByText(/Croiser le Kbis/)).toBeNull();
    expect(screen.getByRole("combobox", { name: "Forme juridique de Bellerive Gestion" }).textContent?.trim()).toBe("");
    // Aucun exemple grisé dans les détails non plus.
    const grises = [...document.querySelectorAll("input, textarea")]
      .map((c) => (c as HTMLInputElement).placeholder)
      // « € » dit l'unité, « 31/12 » le format : pas des exemples.
      .filter((p) => p && p !== "€" && p !== "31/12");
    expect(grises).toEqual([]);
  });
});

describe("objectifs de l'entreprise de la fiche société, champs vierges", () => {
  it("aucun texte grisé dans les zones de saisie", () => {
    render(
      <ObjectifsEntreprise
        valeurs={{
          lectureSituation: "", questionOuverteDirigeant: "", objectifsEntreprise: [],
          objectifsEntrepriseCommentaire: "", fluxIntersocietes: "",
        }}
        poser={vi.fn()}
      />,
    );
    const zones = [...document.querySelectorAll("textarea")];
    expect(zones).toHaveLength(4);
    for (const zone of zones) {
      expect(zone.placeholder).toBe("");
      expect(zone.value).toBe("");
    }
  });
});
