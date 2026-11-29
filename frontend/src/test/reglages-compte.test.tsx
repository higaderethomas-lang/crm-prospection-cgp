/**
 * Rubrique « Compte » des Réglages : la page porte la
 * déconnexion et le formulaire de mot de passe, sortis de la barre du haut.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import Reglages from "@/pages/Reglages";
import * as api from "@/lib/api-reglages";
import * as apiMoi from "@/lib/api";
import * as auth from "@/lib/auth";
import * as apiBilan from "@/lib/api-bilan";
import { ApiError } from "@/lib/api-core";

vi.mock("@/lib/auth", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/auth")>();
  return {
    ...original,
    deconnexion: vi.fn(),
    changerMotDePasse: vi.fn(),
  };
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Reglages />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  // Les autres sections montent avec la page mais ne sont pas jugées ici :
  // lectures laissées en attente, aucun de leurs boutons ne se pose.
  vi.spyOn(api, "lireStatutBoiteGoogle").mockReturnValue(new Promise(() => {}));
  vi.spyOn(api, "lireReglagesMailsRdv").mockReturnValue(new Promise(() => {}));
  /* La carte des hypothèses du bilan monte avec la page, et lit le
     référentiel : sans ce double, l'appel part pour de bon. */
  vi.spyOn(apiBilan, "lireReferentielBilan").mockReturnValue(new Promise(() => {}));
  // Le rail lit `/moi` à la racine de la page (rubriques réservées à
  // l'administrateur du groupe) : sans ce double, l'appel part pour de bon.
  vi.spyOn(apiMoi, "moi").mockReturnValue(new Promise(() => {}));
});

describe("Reglages, rubrique Compte", () => {
  it("la page porte la déconnexion et le formulaire de mot de passe", () => {
    renderPage();
    expect(screen.getByRole("button", { name: "Se déconnecter" })).toBeInTheDocument();
    expect(screen.getByLabelText("Mot de passe actuel")).toBeInTheDocument();
    expect(screen.getByLabelText("Nouveau mot de passe")).toBeInTheDocument();
    expect(screen.getByLabelText("Confirmation")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Changer" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Critères du mot de passe" })).toBeInTheDocument();
  });

  it("Se déconnecter appelle deconnexion()", async () => {
    vi.mocked(auth.deconnexion).mockResolvedValue(undefined);
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Se déconnecter" }));
    await waitFor(() => expect(auth.deconnexion).toHaveBeenCalled());
  });

  it("changer le mot de passe depuis la carte écrit le compte rendu sur place", async () => {
    vi.mocked(auth.changerMotDePasse).mockResolvedValue(undefined);
    renderPage();
    fireEvent.change(screen.getByLabelText("Mot de passe actuel"), {
      target: { value: "actuel-123" },
    });
    fireEvent.change(screen.getByLabelText("Nouveau mot de passe"), {
      target: { value: "Nouveau-123" },
    });
    fireEvent.change(screen.getByLabelText("Confirmation"), {
      target: { value: "Nouveau-123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Changer" }));

    expect(await screen.findByText("Mot de passe changé.")).toBeInTheDocument();
    expect(auth.changerMotDePasse).toHaveBeenCalledWith("actuel-123", "Nouveau-123");
    // Les champs se vident : pas de mot de passe qui traîne à l'écran.
    expect(screen.getByLabelText("Mot de passe actuel")).toHaveValue("");
    expect(screen.getByLabelText("Nouveau mot de passe")).toHaveValue("");
  });

  it("un refus du mot de passe actuel s'écrit dans la carte", async () => {
    // Un refus se vérifie en le provoquant.
    vi.mocked(auth.changerMotDePasse).mockRejectedValue(
      Object.assign(new Error("refus"), { code: "identifiants_invalides", status: 401 }),
    );
    renderPage();
    fireEvent.change(screen.getByLabelText("Mot de passe actuel"), {
      target: { value: "faux-mdp-1" },
    });
    fireEvent.change(screen.getByLabelText("Nouveau mot de passe"), {
      target: { value: "Nouveau-123" },
    });
    fireEvent.change(screen.getByLabelText("Confirmation"), {
      target: { value: "Nouveau-123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Changer" }));

    expect(await screen.findByText("Mot de passe actuel invalide.")).toBeInTheDocument();
  });

  it("un mot de passe refusé par le serveur affiche son message, pas « Erreur réseau »", async () => {
    vi.mocked(auth.changerMotDePasse).mockRejectedValue(
      new ApiError(
        422,
        "mot_de_passe_refuse",
        "Mot de passe refusé : trop faible.",
      ),
    );
    renderPage();
    fireEvent.change(screen.getByLabelText("Mot de passe actuel"), {
      target: { value: "provisoire-1" },
    });
    fireEvent.change(screen.getByLabelText("Nouveau mot de passe"), {
      target: { value: "Motdepasse-1" },
    });
    fireEvent.change(screen.getByLabelText("Confirmation"), {
      target: { value: "Motdepasse-1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Changer" }));

    expect(await screen.findByText("Mot de passe refusé : trop faible.")).toBeInTheDocument();
  });

  it("la garde de confirmation dit en direct si elle correspond au nouveau mot de passe, et la phrase fixe a disparu", () => {
    renderPage();
    expect(screen.queryByText("Différent de l'actuel.")).toBeNull();

    fireEvent.change(screen.getByLabelText("Nouveau mot de passe"), {
      target: { value: "Azerty-12" },
    });
    fireEvent.change(screen.getByLabelText("Confirmation"), {
      target: { value: "Azerty-1" },
    });
    expect(screen.getByText("Ne correspond pas au nouveau mot de passe")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Confirmation"), {
      target: { value: "Azerty-12" },
    });
    expect(screen.getByText("Identique au nouveau mot de passe")).toBeInTheDocument();
  });
});
