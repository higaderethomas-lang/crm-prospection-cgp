/**
 * Une requête authentifiée sans jeton ne part pas : `GardeAuth` voit la
 * session absente et renvoie au login. Avec un jeton, il part en
 * `Authorization: Bearer`. Un 401 du serveur oublie le jeton.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { requete } from "@/lib/api-core";
import { CLE_JETON } from "@/lib/jeton";

const jeton = vi.fn<() => Promise<string | null>>();
vi.mock("@/lib/auth", () => ({ jetonAcces: () => jeton() }));

describe("requete et jeton", () => {
  const assign = vi.fn();
  const locationInitiale = window.location;

  beforeEach(() => {
    Object.defineProperty(window, "location", {
      writable: true,
      value: { pathname: "/crm", search: "", assign },
    });
  });

  afterEach(() => {
    Object.defineProperty(window, "location", { writable: true, value: locationInitiale });
    vi.unstubAllGlobals();
    assign.mockReset();
    jeton.mockReset();
    window.localStorage.clear();
  });

  it("sans jeton, n'interroge pas l'API", async () => {
    jeton.mockResolvedValue(null);
    const fetchEspion = vi.fn();
    vi.stubGlobal("fetch", fetchEspion);

    const erreur = await requete("/leads").catch((e: unknown) => e);

    expect(erreur).toMatchObject({ status: 401, code: "session_absente" });
    expect(fetchEspion).not.toHaveBeenCalled();
  });

  it("avec un jeton, la requête part avec son en-tête", async () => {
    jeton.mockResolvedValue("jeton-de-test");
    const fetchEspion = vi.fn(
      async (_url: string, _init: RequestInit) => new Response("{}", { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchEspion);

    await requete("/leads");
    expect(fetchEspion).toHaveBeenCalledTimes(1);
    const init = fetchEspion.mock.calls[0][1];
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer jeton-de-test");
  });

  it("un 401 oublie le jeton et renvoie au login", async () => {
    window.localStorage.setItem(CLE_JETON, "jeton-perime");
    jeton.mockResolvedValue("jeton-perime");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(
      JSON.stringify({ erreur: { code: "jeton_invalide", message: "Jeton invalide." } }),
      { status: 401 },
    )));

    const erreur = await requete("/leads").catch((e: unknown) => e);

    expect(erreur).toMatchObject({ status: 401 });
    expect(window.localStorage.getItem(CLE_JETON)).toBeNull();
    expect(assign).toHaveBeenCalledWith(expect.stringMatching(/^\/login\?motif=session_expiree/));
  });
});
