/**
 * Une session expirée dit ce qui s'est passé et ramène où on était
 * (reste de la passe fix34, campagne nav10).
 *
 * Un 401 éjectait vers `/login` sans un mot et sans destination : le conseiller
 * atterrissait sur un formulaire dont le contenu entier était « Connexion /
 * Email / Mot de passe / Se connecter », puis sur « / » après reconnexion. Un
 * 401 tombé pendant la saisie d'une proposition l'emportait donc entière, sans
 * avertissement et sans retour.
 *
 * **Ce que ce fichier ne tient pas, parce que rien ne le fait** : il n'y a
 * aucune reprise de session ni aucun brouillon sauvegardé. La saisie est
 * toujours perdue ; ce qui change est qu'on le dit et qu'on revient sur l'écran
 * où elle avait lieu.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { ApiError, cibleApres401, requete } from "@/lib/api-core";

const connexion = vi.fn(async (_email: string, _motDePasse: string) => undefined);

vi.mock("@/lib/auth", () => ({
  jetonAcces: async () => "jeton-de-test",
  connexion: (email: string, motDePasse: string) => connexion(email, motDePasse),
}));

import Login from "@/pages/Login";

function reponse401(code: string) {
  return new Response(
    JSON.stringify({ erreur: { code, message: "Message du back." } }),
    { status: 401, headers: { "Content-Type": "application/json" } },
  );
}

describe("cibleApres401 : ce que l'API met dans l'URL de login", () => {
  it("une session expirée porte son motif et la destination perdue", () => {
    expect(
      cibleApres401(undefined, { pathname: "/allocations/new", search: "?edit_id=42" }),
    ).toBe("?motif=session_expiree&retour=%2Fallocations%2Fnew%3Fedit_id%3D42");
  });

  it("un compte non provisionné garde son motif seul : rien à reprendre", () => {
    // Se reconnecter ne provisionne pas un compte : une destination de retour
    // n'aurait servi qu'à rejouer la même éjection.
    expect(
      cibleApres401("compte_non_provisionne", { pathname: "/crm", search: "" }),
    ).toBe("?motif=compte_non_provisionne");
  });
});

describe("requete : l'éjection réelle sur 401", () => {
  const assign = vi.fn();
  const locationInitiale = window.location;

  beforeEach(() => {
    Object.defineProperty(window, "location", {
      writable: true,
      value: { pathname: "/allocations/new", search: "?mode=allocation", assign },
    });
  });

  afterEach(() => {
    Object.defineProperty(window, "location", {
      writable: true,
      value: locationInitiale,
    });
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("le motif et le retour partent dans l'URL", async () => {
    vi.stubGlobal("fetch", async () => reponse401("non_authentifie"));
    await expect(requete("/propositions")).rejects.toBeInstanceOf(ApiError);
    expect(assign).toHaveBeenCalledWith(
      "/login?motif=session_expiree&retour=%2Fallocations%2Fnew%3Fmode%3Dallocation",
    );
  });

  it("déjà sur /login : aucune redirection, la boucle reste fermée", async () => {
    window.location.pathname = "/login";
    vi.stubGlobal("fetch", async () => reponse401("non_authentifie"));
    await expect(requete("/propositions")).rejects.toBeInstanceOf(ApiError);
    expect(assign).not.toHaveBeenCalled();
  });
});

function rendreLogin(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/allocations/new" element={<p>Wizard d'allocation</p>} />
        <Route path="/" element={<p>Accueil</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Login : ce que la page fait des deux paramètres", () => {
  it("dit pourquoi on est là plutôt que d'afficher un formulaire nu", () => {
    rendreLogin("/login?motif=session_expiree&retour=%2Fallocations%2Fnew");
    expect(screen.getByText("Votre session a expiré, reconnectez-vous.")).toBeTruthy();
  });

  it("sans motif, la page reste muette : une déconnexion volontaire n'est pas un incident", () => {
    rendreLogin("/login");
    expect(screen.queryByText(/session a expiré/)).toBeNull();
    expect(screen.queryByText(/Compte non provisionné/)).toBeNull();
  });

  it("le compte non provisionné garde son message d'origine", () => {
    rendreLogin("/login?motif=compte_non_provisionne");
    expect(
      screen.getByText("Compte non provisionné ou désactivé. Contactez l'administrateur."),
    ).toBeTruthy();
  });
});

describe("Login : où la reconnexion ramène", () => {
  async function seConnecter() {
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "conseiller@cabinet.test" },
    });
    fireEvent.change(screen.getByLabelText("Mot de passe"), {
      target: { value: "secret" },
    });
    // La soumission enchaîne un `await` : sans `act`, la navigation qui suit
    // tombe hors du cycle de rendu que React surveille.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
    });
  }

  afterEach(() => connexion.mockClear());

  it("sur l'écran d'où le 401 a éjecté", async () => {
    rendreLogin("/login?motif=session_expiree&retour=%2Fallocations%2Fnew");
    await seConnecter();
    await waitFor(() => expect(screen.getByText("Wizard d'allocation")).toBeTruthy());
  });

  it("sur l'accueil quand aucun retour n'est donné", async () => {
    rendreLogin("/login");
    await seConnecter();
    await waitFor(() => expect(screen.getByText("Accueil")).toBeTruthy());
  });

  it("jamais sur un site tiers glissé dans l'URL", async () => {
    // `retour` vient de l'extérieur : un chemin protocole-relatif emmènerait le
    // conseiller ailleurs avec une session fraîche.
    rendreLogin("/login?retour=%2F%2Fcabinet.example%2Fpiege");
    await seConnecter();
    await waitFor(() => expect(screen.getByText("Accueil")).toBeTruthy());
  });
});
