import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import GardeAuth from "@/components/GardeAuth";
import { CLE_JETON } from "@/lib/jeton";

function encoder(objet: unknown): string {
  return btoa(JSON.stringify(objet)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function jwt(claims: Record<string, unknown>): string {
  return `${encoder({ alg: "HS256" })}.${encoder(claims)}.sig`;
}
const exp = () => Math.floor(Date.now() / 1000) + 3600;

function rendre(chemin: string) {
  return render(
    <MemoryRouter initialEntries={[chemin]}>
      <Routes>
        <Route path="/login" element={<p>écran de connexion</p>} />
        <Route element={<GardeAuth />}>
          <Route path="/changer-mot-de-passe" element={<p>changer le mot de passe</p>} />
          <Route path="/crm" element={<p>le crm</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

// Par défaut, le serveur refuse la connexion automatique (réglage vide).
function serveurRefuse() {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(
    JSON.stringify({ erreur: { code: "connexion_automatique_desactivee", message: "" } }),
    { status: 404, headers: { "Content-Type": "application/json" } },
  )));
}

beforeEach(serveurRefuse);
afterEach(() => {
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe("GardeAuth", () => {
  it("sans jeton et connexion automatique refusée, renvoie au login", async () => {
    rendre("/crm");
    expect(await screen.findByText("écran de connexion")).toBeInTheDocument();
  });

  it("sans jeton, la connexion automatique ouvre la page", async () => {
    const jeton = jwt({ sub: "u1", exp: exp() });
    const fetchEspion = vi.fn(async (_url: RequestInfo | URL) => new Response(
      JSON.stringify({ jeton, expire_le: "2099-01-01T00:00:00Z" }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    ));
    vi.stubGlobal("fetch", fetchEspion);
    rendre("/crm");
    expect(await screen.findByText("le crm")).toBeInTheDocument();
    expect(String(fetchEspion.mock.calls[0]?.[0])).toMatch(/\/auth\/connexion-automatique$/);
    expect(window.localStorage.getItem(CLE_JETON)).toBe(jeton);
  });

  it("avec un jeton valide, ouvre la page", () => {
    window.localStorage.setItem(CLE_JETON, jwt({ sub: "u1", exp: exp() }));
    rendre("/crm");
    expect(screen.getByText("le crm")).toBeInTheDocument();
  });

  it("doit_changer_mdp mène au changement du mot de passe", () => {
    window.localStorage.setItem(CLE_JETON, jwt({ sub: "u1", exp: exp(), doit_changer_mdp: true }));
    rendre("/crm");
    expect(screen.getByText("changer le mot de passe")).toBeInTheDocument();
  });

  it("un jeton expiré renvoie au login", async () => {
    window.localStorage.setItem(CLE_JETON, jwt({ sub: "u1", exp: 10 }));
    rendre("/crm");
    expect(await screen.findByText("écran de connexion")).toBeInTheDocument();
  });
});
