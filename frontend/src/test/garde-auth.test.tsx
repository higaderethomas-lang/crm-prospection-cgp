import { afterEach, describe, expect, it } from "vitest";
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

afterEach(() => window.localStorage.clear());

describe("GardeAuth", () => {
  it("sans jeton, renvoie au login", () => {
    rendre("/crm");
    expect(screen.getByText("écran de connexion")).toBeInTheDocument();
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

  it("un jeton expiré renvoie au login", () => {
    window.localStorage.setItem(CLE_JETON, jwt({ sub: "u1", exp: 10 }));
    rendre("/crm");
    expect(screen.getByText("écran de connexion")).toBeInTheDocument();
  });
});
