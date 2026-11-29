/**
 * LA CONFIRMATION DE SUPPRESSION D'UNE FICHE : elle dit d'avance ce que le serveur fera. Une fiche sans
 * trace opposable part avec ce qui pendait à elle ; une fiche qui en porte
 * est archivée (traces conservées cinq ans) ; un refus se dit avant le clic.
 */
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ApercuSuppression } from "@/lib/api-base-client";

const apercuSuppression = vi.fn();
vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  apercuSuppression: (id: string) => apercuSuppression(id),
}));

import {
  ConfirmationSuppressionFiche, texteSuppression,
} from "@/components/crm/ConfirmationSuppressionFiche";

const suppression = (supprimes: Record<string, number>): ApercuSuppression => ({
  mode: "suppression", supprimes, conserves: {}, refus: null,
});
const archivage = (conserves: Record<string, number>): ApercuSuppression => ({
  mode: "archivage", supprimes: {}, conserves, refus: null,
});

describe("le texte de la confirmation", () => {
  it("suppression : ce qui part, compté", () => {
    expect(texteSuppression(suppression({ rendez_vous: 3, opportunites: 2, interactions: 5 }))).toBe(
      "Êtes-vous sûr de vouloir supprimer cette fiche ? Toutes ses informations seront supprimées : "
      + "3 rendez-vous, 2 opportunités et 5 interactions. Cette action est définitive.",
    );
  });

  it("suppression d'une fiche vide : pas de liste", () => {
    expect(texteSuppression(suppression({}))).toBe(
      "Êtes-vous sûr de vouloir supprimer cette fiche ? Toutes ses informations seront supprimées. "
      + "Cette action est définitive.",
    );
  });

  it("suppression : le singulier", () => {
    expect(texteSuppression(suppression({ opportunites: 1, mails_programmes: 1 }))).toContain(
      ": 1 opportunité et 1 mail programmé.",
    );
  });

  it("archivage : ce qui est conservé cinq ans", () => {
    expect(texteSuppression(archivage({ affaires: 2, controles_lcbft: 1 }))).toBe(
      "Êtes-vous sûr de vouloir supprimer cette fiche ? Elle disparaîtra de vos listes, du pipe et de "
      + "l'agenda. 2 affaires et 1 contrôle LCB-FT sont conservés 5 ans sans être visibles.",
    );
  });

  it("archivage : une seule trace s'accorde au singulier et au genre", () => {
    expect(texteSuppression(archivage({ affaires: 1 }))).toContain(
      "1 affaire est conservée 5 ans sans être visible.",
    );
    expect(texteSuppression(archivage({ affaires: 2 }))).toContain("2 affaires sont conservées 5 ans");
  });
});

function afficher(surConfirmer = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ConfirmationSuppressionFiche
        personneId="p1" nom="Serge KLEIN" ouvert surOuvert={vi.fn()} surConfirmer={surConfirmer}
      />
    </QueryClientProvider>,
  );
  return surConfirmer;
}

beforeEach(() => {
  apercuSuppression.mockReset();
});

describe("la fenêtre", () => {
  it("nomme la fiche, lit l'aperçu, puis laisse supprimer", async () => {
    apercuSuppression.mockResolvedValue(suppression({ rendez_vous: 1 }));
    const surConfirmer = afficher();

    expect(screen.getByText("Supprimer la fiche de Serge KLEIN ?")).toBeInTheDocument();
    expect(apercuSuppression).toHaveBeenCalledWith("p1");
    await screen.findByText(/Toutes ses informations seront supprimées : 1 rendez-vous\./);
    const bouton = screen.getByRole("button", { name: "Supprimer" });
    await waitFor(() => expect(bouton).toBeEnabled());
    expect(screen.getByRole("button", { name: "Annuler" })).toBeInTheDocument();

    await act(async () => { fireEvent.click(bouton); });
    expect(surConfirmer).toHaveBeenCalledTimes(1);
  });

  it("archivage : dit ce qui est conservé", async () => {
    apercuSuppression.mockResolvedValue(archivage({ affaires: 2, controles_lcbft: 1 }));
    afficher();

    expect(
      await screen.findByText(/2 affaires et 1 contrôle LCB-FT sont conservés 5 ans/),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Supprimer" })).toBeEnabled());
  });

  it("un refus se dit d'avance, et « Supprimer » reste grisé", async () => {
    apercuSuppression.mockResolvedValue({
      ...suppression({}),
      refus: {
        code: "dirige_une_societe",
        message: "Cette personne dirige ou signe pour une société : supprimez d'abord la fiche société, ou désignez quelqu'un d'autre.",
        details: { societes: "Bellerive Gestion" },
      },
    });
    const surConfirmer = afficher();

    await screen.findByText(/Cette personne dirige ou signe pour une société/);
    expect(screen.getByRole("button", { name: "Supprimer" })).toBeDisabled();
    expect(surConfirmer).not.toHaveBeenCalled();
  });

  it("tant que l'aperçu n'est pas lu, rien ne part", () => {
    apercuSuppression.mockReturnValue(new Promise(() => {}));
    afficher();

    expect(screen.getByText(/Lecture de ce que la suppression emporterait/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Supprimer" })).toBeDisabled();
  });
});
