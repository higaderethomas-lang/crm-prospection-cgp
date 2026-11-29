/**
 * Un seul écran, réservé à l'administrateur de la plateforme, règle les
 * hypothèses de calcul de tous les
 * cabinets (barème, PFU, taux d'emprunt, rendements des profils, inflation,
 * mois d'épargne de précaution). Même formulaire que celui du cabinet.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";

import { CarteParametresPlateforme } from "@/components/reglages/CarteParametresBilan";
import { enregistrerParametresBilanPlateforme, lireParametresBilanPlateforme } from "@/lib/api-reglages";

vi.mock("@/lib/api-reglages", async (importer) => ({
  ...(await importer<typeof import("@/lib/api-reglages")>()),
  lireParametresBilanPlateforme: vi.fn(),
  enregistrerParametresBilanPlateforme: vi.fn(),
}));

const REPONSE = {
  parametres: { revenus: { prelevements_sociaux_pct: 18.6 }, projection: { inflation_pct: 3 } },
  hypotheses: [
    { cle: "revenus.prelevements_sociaux_pct", libelle: "Prélèvements sociaux, cas général (%)", valeur: 18.6, defaut: 18.6, min: 0, max: 100 },
    { cle: "projection.inflation_pct", libelle: "Projection : inflation (%)", valeur: 3, defaut: 3, min: 0, max: 100 },
  ],
  modifiable: true,
};

function afficher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}><CarteParametresPlateforme /></QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(lireParametresBilanPlateforme).mockResolvedValue(REPONSE as never);
  vi.mocked(enregistrerParametresBilanPlateforme).mockResolvedValue(REPONSE as never);
});

describe("Carte des hypothèses, tous les cabinets", () => {
  it("annonce sa portée : toute la plateforme", async () => {
    afficher();
    expect(await screen.findByText("Toute la plateforme")).toBeInTheDocument();
    expect(screen.getByText("Hypothèses de calcul, tous les cabinets")).toBeInTheDocument();
  });

  it("liste les prélèvements, l'inflation et les rendements au même endroit", async () => {
    afficher();
    const prelevements = await screen.findByLabelText("Prélèvements sociaux, cas général (%)");
    expect((prelevements as HTMLInputElement).value).toMatch(/^18[.,]6$/);
    expect(screen.getByLabelText("Projection : inflation (%)")).toHaveValue("3");
  });

  it("n'envoie que l'hypothèse modifiée, vers le réglage central", async () => {
    afficher();
    fireEvent.change(await screen.findByLabelText("Prélèvements sociaux, cas général (%)"), { target: { value: "33" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(enregistrerParametresBilanPlateforme).toHaveBeenCalledWith({ revenus: { prelevements_sociaux_pct: 33 } }),
    );
  });

  it("rien modifié : rien ne part", async () => {
    afficher();
    await screen.findByLabelText("Prélèvements sociaux, cas général (%)");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Aucune hypothèse modifiée.")).toBeInTheDocument();
    expect(enregistrerParametresBilanPlateforme).not.toHaveBeenCalled();
  });
});
