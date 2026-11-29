import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, requete } from "@/lib/api-core";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

function reponse401(code: string) {
  return new Response(
    JSON.stringify({ erreur: { code, message: "Message du back." } }),
    { status: 401, headers: { "Content-Type": "application/json" } },
  );
}

describe("requete : redirection sur 401", () => {
  const assign = vi.fn();
  const locationInitiale = window.location;

  beforeEach(() => {
    Object.defineProperty(window, "location", {
      writable: true,
      value: { pathname: "/crm", search: "", assign },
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

  it("compte_non_provisionne : le motif part dans l'URL de login", async () => {
    vi.stubGlobal("fetch", async () => reponse401("compte_non_provisionne"));
    await expect(requete("/leads")).rejects.toMatchObject({
      status: 401,
      code: "compte_non_provisionne",
    });
    expect(assign).toHaveBeenCalledWith("/login?motif=compte_non_provisionne");
  });

  // Une session expirée porte elle aussi son motif et la
  // destination d'où elle éjecte : `session-expiree-retour.test.tsx` tient le
  // détail des deux paramètres et ce que `pages/Login.tsx` en fait.
  it("session expirée : motif et destination de retour", async () => {
    vi.stubGlobal("fetch", async () => reponse401("non_authentifie"));
    await expect(requete("/leads")).rejects.toBeInstanceOf(ApiError);
    expect(assign).toHaveBeenCalledWith("/login?motif=session_expiree&retour=%2Fcrm");
  });

  it("déjà sur /login : aucune redirection (pas de boucle)", async () => {
    window.location.pathname = "/login";
    vi.stubGlobal("fetch", async () => reponse401("non_authentifie"));
    await expect(requete("/leads")).rejects.toBeInstanceOf(ApiError);
    expect(assign).not.toHaveBeenCalled();
  });
});
