/**
 * Contrat de connexion : `POST /auth/connexion`, jeton en `localStorage`
 * (`crm.jeton`), drapeau `doit_changer_mdp` lu dans le jeton.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  CLE_JETON, connexion, deconnexion, lireSession, sessionDepuisJeton,
} from "@/lib/auth";

function encoder(objet: unknown): string {
  return btoa(JSON.stringify(objet)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function jwt(claims: Record<string, unknown>): string {
  return `${encoder({ alg: "HS256", typ: "JWT" })}.${encoder(claims)}.signature`;
}

const dans12h = () => Math.floor(Date.now() / 1000) + 12 * 3600;

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("sessionDepuisJeton", () => {
  it("lit sub et doit_changer_mdp", () => {
    const session = sessionDepuisJeton(jwt({ sub: "u1", exp: dans12h(), doit_changer_mdp: true }));
    expect(session).toMatchObject({ utilisateurId: "u1", doitChangerMdp: true });
  });

  it("un jeton expiré ne fait pas de session", () => {
    expect(sessionDepuisJeton(jwt({ sub: "u1", exp: 1 }))).toBeNull();
  });

  it("un jeton illisible ne fait pas de session", () => {
    expect(sessionDepuisJeton("pas-un-jwt")).toBeNull();
    expect(sessionDepuisJeton(null)).toBeNull();
  });
});

describe("connexion", () => {
  it("poste email et mot_de_passe, garde le jeton", async () => {
    const jeton = jwt({ sub: "u1", exp: dans12h(), doit_changer_mdp: false });
    const fetchEspion = vi.fn(async (_url: string, _init: RequestInit) =>
      new Response(JSON.stringify({ jeton, expire_le: "2030-01-01T00:00:00Z" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchEspion);

    await connexion("a@exemple.fr", "secret");

    const [url, init] = fetchEspion.mock.calls[0];
    expect(url).toMatch(/\/auth\/connexion$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ email: "a@exemple.fr", mot_de_passe: "secret" });
    expect(window.localStorage.getItem(CLE_JETON)).toBe(jeton);
    expect(lireSession()?.utilisateurId).toBe("u1");
    expect(lireSession()?.jeton).toBe(jeton);
  });

  it("401 : identifiants invalides, aucun jeton gardé", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(
      JSON.stringify({ erreur: { code: "identifiants_invalides", message: "Identifiants invalides." } }),
      { status: 401 },
    )));

    await expect(connexion("a@exemple.fr", "faux")).rejects.toMatchObject({
      status: 401, code: "identifiants_invalides",
    });
    expect(window.localStorage.getItem(CLE_JETON)).toBeNull();
  });

  it("la déconnexion oublie le jeton, sans appel", async () => {
    window.localStorage.setItem(CLE_JETON, jwt({ sub: "u1", exp: dans12h() }));
    const fetchEspion = vi.fn();
    vi.stubGlobal("fetch", fetchEspion);

    await deconnexion();

    expect(window.localStorage.getItem(CLE_JETON)).toBeNull();
    expect(fetchEspion).not.toHaveBeenCalled();
  });
});
