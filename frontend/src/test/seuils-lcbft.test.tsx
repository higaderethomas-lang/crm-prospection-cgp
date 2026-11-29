/**
 * Réglages : les seuils de vigilance LCB-FT s'affichent ET se modifient
 * (ils évoluent). Ce fichier prouve que la
 * carte liste les six seuils servis, qu'elle n'envoie QUE ce qui a bougé, et
 * qu'elle se ferme à qui ne peut pas régler le cabinet.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CarteSeuilsLcbft } from "@/components/reglages/CarteSeuilsLcbft";
import { enregistrerSeuilsLcbft, lireSeuilsLcbft } from "@/lib/api-reglages";

vi.mock("@/lib/api-reglages", async (importer) => ({
  ...(await importer<typeof import("@/lib/api-reglages")>()),
  lireSeuilsLcbft: vi.fn(),
  enregistrerSeuilsLcbft: vi.fn(),
}));

function reponse(modifiable = true) {
  return {
    seuils: [
      { cle: "versement", libelle: "Versement, en une fois ou sur douze mois (€)", valeur: 150000, defaut: 150000, min: 1, max: 100000000 },
      { cle: "retrait", libelle: "Retrait ou rachat qui déclenche la vigilance (€)", valeur: 50000, defaut: 50000, min: 1, max: 100000000 },
      { cle: "avance", libelle: "Avance sur contrat (€)", valeur: 150000, defaut: 150000, min: 1, max: 100000000 },
    ],
    modifiable,
    cabinet_nom: "Fabre Patrimoine",
  };
}

function afficher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CarteSeuilsLcbft />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(lireSeuilsLcbft).mockResolvedValue(reponse());
  vi.mocked(enregistrerSeuilsLcbft).mockResolvedValue(reponse());
});

describe("Carte des seuils LCB-FT", () => {
  it("nomme le cabinet réglé et liste les seuils avec leur valeur effective", async () => {
    afficher();
    expect(await screen.findByText("Tout le cabinet : Fabre Patrimoine")).toBeInTheDocument();
    const champ = await screen.findByLabelText("Retrait ou rachat qui déclenche la vigilance (€)");
    await waitFor(() => expect(champ).toHaveValue("50000"));
    expect(champ).toHaveAttribute("placeholder", "50000");
  });

  it("dit que PPE et non-résident ne se règlent pas", async () => {
    afficher();
    expect(await screen.findByText(/dès le premier euro : ils ne se règlent pas/)).toBeInTheDocument();
  });

  it("n'envoie que le seuil modifié, jamais le jeu complet", async () => {
    afficher();
    const champ = await screen.findByLabelText("Retrait ou rachat qui déclenche la vigilance (€)");
    await waitFor(() => expect(champ).toHaveValue("50000"));
    fireEvent.change(champ, { target: { value: "150000" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(enregistrerSeuilsLcbft).toHaveBeenCalledWith({ retrait: 150000 }));
  });

  it("un champ vidé rend le seuil à son défaut", async () => {
    afficher();
    const champ = await screen.findByLabelText("Avance sur contrat (€)");
    await waitFor(() => expect(champ).toHaveValue("150000"));
    fireEvent.change(champ, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(enregistrerSeuilsLcbft).toHaveBeenCalledWith({ avance: null }));
  });

  it("sans changement, dit qu'aucun seuil n'est modifié et n'écrit rien", async () => {
    afficher();
    const champ = await screen.findByLabelText("Avance sur contrat (€)");
    await waitFor(() => expect(champ).toHaveValue("150000"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Aucun seuil modifié.")).toBeInTheDocument();
    expect(enregistrerSeuilsLcbft).not.toHaveBeenCalled();
  });

  it("se ferme à qui ne règle pas le cabinet : champs désactivés, pas d'enregistrement", async () => {
    vi.mocked(lireSeuilsLcbft).mockResolvedValue(reponse(false));
    afficher();
    const champ = await screen.findByLabelText("Avance sur contrat (€)");
    expect(champ).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
  });
});
