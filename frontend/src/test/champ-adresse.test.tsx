import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  suggestionsAdresse: vi.fn(async () => ({
    elements: [{ libelle: "10 Rue de la Paix 75002 Paris", adresse: "10 Rue de la Paix", code_postal: "75002", ville: "Paris" }],
  })),
}));

import { ChampAdresse } from "@/components/commun/ChampAdresse";

afterEach(cleanup);

describe("la saisie d'adresse", () => {
  it("propose l'adresse complète et remplit rue, code postal, ville au choix", async () => {
    const surChoix = vi.fn();
    render(<ChampAdresse valeur="10 rue de la" surSaisie={() => {}} surChoix={surChoix} />);
    fireEvent.focus(screen.getByLabelText("Adresse"));
    fireEvent.change(screen.getByLabelText("Adresse"), { target: { value: "10 rue de la paix" } });
    const option = await screen.findByRole("option", { name: /10 Rue de la Paix 75002 Paris/ }, { timeout: 2000 });
    fireEvent.click(option);
    await waitFor(() => expect(surChoix).toHaveBeenCalledWith({ adresse: "10 Rue de la Paix", codePostal: "75002", ville: "Paris" }));
  });

  it("ne cherche rien sous trois caractères", () => {
    render(<ChampAdresse valeur="" surSaisie={() => {}} surChoix={() => {}} />);
    fireEvent.change(screen.getByLabelText("Adresse"), { target: { value: "10" } });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("une réponse arrivée après qu'on a quitté le champ n'ouvre pas la liste", async () => {
    render(<ChampAdresse valeur="" surSaisie={() => {}} surChoix={() => {}} />);
    const champ = screen.getByLabelText("Adresse");
    fireEvent.focus(champ);
    fireEvent.change(champ, { target: { value: "12 rue des lilas" } });
    fireEvent.blur(champ);
    await new Promise((r) => setTimeout(r, 600));
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("Échap ferme la liste", async () => {
    render(<ChampAdresse valeur="" surSaisie={() => {}} surChoix={() => {}} />);
    const champ = screen.getByLabelText("Adresse");
    fireEvent.focus(champ);
    fireEvent.change(champ, { target: { value: "10 rue de la paix" } });
    await screen.findByRole("listbox", {}, { timeout: 2000 });
    fireEvent.keyDown(champ, { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});
