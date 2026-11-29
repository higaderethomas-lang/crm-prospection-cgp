/**
 * Le sélecteur de conseiller de la fiche réassigne une personne de TOUT statut :
 * sans lui, seul le drawer des leads saurait le faire, et les prospects importés
 * sans conseiller resteraient orphelins.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { SelecteurConseillerFiche } from "@/components/crm/SelecteurConseillerFiche";
import * as api from "@/lib/api";


function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const rendu = render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return { client, ...rendu };
}

/** Choisir dans le menu ne réassigne pas directement : une
 *  confirmation nomme le conseiller qui reçoit la fiche. */
async function confirmer(attendu: RegExp) {
  const confirmation = await screen.findByRole("alertdialog");
  expect(confirmation).toHaveTextContent(attendu);
  fireEvent.click(within(confirmation).getByRole("button", { name: "Réassigner" }));
}

const CONSEILLERS = [
  { id: "c1", nom: "Martin", prenom: "Tristan", cabinets: [] },
  { id: "c2", nom: "Mercier", prenom: "Julien", cabinets: [] },
];

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "referentielConseillers").mockResolvedValue({
    elements: CONSEILLERS,
  } as never);
});

describe("SelecteurConseillerFiche", () => {
  it("affiche l'affectation courante, en majuscules de famille", async () => {
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId="c1" />);
    // L'étiquette n'apparaît qu'une fois le référentiel chargé.
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: "Conseiller de la fiche" }),
      ).toHaveTextContent("Tristan MARTIN"),
    );
  });

  it("sans affectation : « Non assigné »", async () => {
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId={null} />);
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: "Conseiller de la fiche" }),
      ).toHaveTextContent("Non assigné"),
    );
  });

  it("référentiel en chargement : désactivé, jamais « Non assigné » à tort", () => {
    // Pendant le chargement, un trigger vide et un menu réduit à « Non assigné »
    // feraient d'un clic de curiosité une vraie désassignation.
    vi.spyOn(api, "referentielConseillers").mockReturnValue(
      new Promise(() => {}) as never,
    );
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId="c1" />);
    const combobox = screen.getByRole("combobox", {
      name: "Conseiller de la fiche",
    });
    expect(combobox).toBeDisabled();
    expect(combobox).not.toHaveTextContent("Non assigné");
  });

  it("référentiel en erreur : désactivé avec un message court", async () => {
    vi.spyOn(api, "referentielConseillers").mockRejectedValue(
      new api.ApiError(500, "erreur_interne", "Erreur interne du serveur."),
    );
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId="c1" />);
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: "Conseiller de la fiche" }),
      ).toHaveTextContent("Conseillers indisponibles"),
    );
    expect(
      screen.getByRole("combobox", { name: "Conseiller de la fiche" }),
    ).toBeDisabled();
  });

  it("choisir un conseiller réassigne, invalide et confirme", async () => {
    const reassigner = vi.spyOn(api, "reassignerConseiller").mockResolvedValue({
      id: "p1", conseiller_id: "c2", conseiller_nom: "Julien MERCIER",
    });
    const { client } = renderAvecQuery(
      <SelecteurConseillerFiche personneId="p1" conseillerId="c1" />,
    );
    const spy = vi.spyOn(client, "invalidateQueries");

    const combobox = screen.getByRole("combobox", {
      name: "Conseiller de la fiche",
    });
    await waitFor(() => expect(combobox).toBeEnabled());
    fireEvent.click(combobox);
    fireEvent.click(await screen.findByRole("option", { name: "Julien MERCIER" }));
    expect(reassigner).not.toHaveBeenCalled();
    await confirmer(/Julien MERCIER/);

    await waitFor(() => expect(reassigner).toHaveBeenCalledWith("p1", "c2"));
    const cles = spy.mock.calls.map(([f]) => JSON.stringify(f?.queryKey));
    expect(cles).toContain(JSON.stringify(["fiche-patrimoniale", "p1"]));
    expect(cles).toContain(JSON.stringify(["crm"]));
    expect(cles).toContain(JSON.stringify(["base-client"]));
  });

  it("la confirmation porte une description, sans avertissement Radix", async () => {
    const avertir = vi.spyOn(console, "warn").mockImplementation(() => {});
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId="c1" />);
    const combobox = screen.getByRole("combobox", { name: "Conseiller de la fiche" });
    await waitFor(() => expect(combobox).toBeEnabled());
    fireEvent.click(combobox);
    fireEvent.click(await screen.findByRole("option", { name: "Julien MERCIER" }));

    expect(await screen.findByRole("alertdialog")).toHaveAccessibleDescription(/Julien MERCIER/);
    expect(
      avertir.mock.calls.some(([m]) => String(m).includes("requires a description")),
    ).toBe(false);
  });

  it("« Non assigné » désassigne (null explicite)", async () => {
    const reassigner = vi.spyOn(api, "reassignerConseiller").mockResolvedValue({
      id: "p1", conseiller_id: null, conseiller_nom: null,
    });
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId="c1" />);

    const combobox = screen.getByRole("combobox", {
      name: "Conseiller de la fiche",
    });
    await waitFor(() => expect(combobox).toBeEnabled());
    fireEvent.click(combobox);
    fireEvent.click(await screen.findByRole("option", { name: "Non assigné" }));
    await confirmer(/Retirer le conseiller/);

    await waitFor(() => expect(reassigner).toHaveBeenCalledWith("p1", null));
  });

  it("échec serveur : le message du serveur remonte à l'écran", async () => {
    vi.spyOn(api, "reassignerConseiller").mockRejectedValue(
      new api.ApiError(404, "introuvable", "Conseiller introuvable."),
    );
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId={null} />);

    const combobox = screen.getByRole("combobox", {
      name: "Conseiller de la fiche",
    });
    await waitFor(() => expect(combobox).toBeEnabled());
    fireEvent.click(combobox);
    fireEvent.click(await screen.findByRole("option", { name: "Tristan MARTIN" }));
    await confirmer(/Tristan MARTIN/);

    await waitFor(() =>
      expect(screen.getByText("Conseiller introuvable.")).toBeInTheDocument(),
    );
  });

  it("annuler la confirmation ne réassigne rien", async () => {
    const reassigner = vi.spyOn(api, "reassignerConseiller");
    renderAvecQuery(<SelecteurConseillerFiche personneId="p1" conseillerId="c1" />);
    const combobox = screen.getByRole("combobox", { name: "Conseiller de la fiche" });
    await waitFor(() => expect(combobox).toBeEnabled());
    fireEvent.click(combobox);
    fireEvent.click(await screen.findByRole("option", { name: "Julien MERCIER" }));
    const confirmation = await screen.findByRole("alertdialog");
    fireEvent.click(within(confirmation).getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(reassigner).not.toHaveBeenCalled();
    expect(combobox).toHaveTextContent("Tristan MARTIN");
  });
});
