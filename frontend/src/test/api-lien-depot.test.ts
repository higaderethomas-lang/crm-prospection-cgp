/**
 * Endpoints CGP du lien de dépôt :
 * obtenir ou créer (ne révoque que sur renouveler explicite), lire l'état
 * (chemin du lien vivant relisible), révoquer. Appels authentifiés
 * ordinaires : ils passent par `requete` (api-core), au contraire du
 * client public (api-depot-public).
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const { jetonAccesMock } = vi.hoisted(() => ({
  jetonAccesMock: vi.fn(async () => "jeton-de-test"),
}));
vi.mock("@/lib/auth", () => ({ jetonAcces: jetonAccesMock }));

import {
  etatLienDepot,
  genererLienDepot,
  revoquerLienDepot,
  urlPubliqueDepot,
  type EtatLienDepot,
} from "@/lib/api-lien-depot";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("genererLienDepot", () => {
  it("POST authentifié, rend le clair et l'échéance", async () => {
    let requeteRecue: { url: string; init: RequestInit } | undefined;
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      requeteRecue = { url, init };
      return new Response(
        JSON.stringify({
          jeton: "clair-une-fois",
          chemin: "/depot/clair-une-fois",
          expire_le: "2026-10-13T00:00:00Z",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    });

    const lien = await genererLienDepot("p1");

    expect(requeteRecue?.url).toBe("http://localhost:8000/api/v1/personnes/p1/lien-depot");
    expect(requeteRecue?.init.method).toBe("POST");
    const entetes = requeteRecue?.init.headers as Record<string, string>;
    expect(entetes.Authorization).toBe("Bearer jeton-de-test");
    expect(lien.chemin).toBe("/depot/clair-une-fois");
    expect(lien.expire_le).toBe("2026-10-13T00:00:00Z");
  });

  it("renouveler explicite : le paramètre part en query string", async () => {
    let urlRecue: string | undefined;
    vi.stubGlobal("fetch", async (url: string) => {
      urlRecue = url;
      return new Response(
        JSON.stringify({
          jeton: "jeton-neuf",
          chemin: "/depot/jeton-neuf",
          expire_le: "2026-10-13T00:00:00Z",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    });

    await genererLienDepot("p1", { renouveler: true });

    expect(urlRecue).toBe(
      "http://localhost:8000/api/v1/personnes/p1/lien-depot?renouveler=true",
    );
  });
});

describe("etatLienDepot", () => {
  it("GET authentifié, rend l'état complet", async () => {
    const corps: EtatLienDepot = {
      etat: "vivant",
      cree_le: "2026-08-14T09:00:00Z",
      expire_le: "2026-10-13T09:00:00Z",
      ouvert_le: null,
      revocable: true,
      chemin: "/depot/jeton-vivant",
      nb_pieces_recues: 2,
      derniere_piece_le: "2026-08-14T10:00:00Z",
    };
    let urlRecue: string | undefined;
    vi.stubGlobal("fetch", async (url: string) => {
      urlRecue = url;
      return new Response(JSON.stringify(corps), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const etat = await etatLienDepot("p1");

    expect(urlRecue).toBe("http://localhost:8000/api/v1/personnes/p1/lien-depot");
    expect(etat).toEqual(corps);
  });
});

describe("revoquerLienDepot", () => {
  it("DELETE authentifié, 204 sans corps", async () => {
    let requeteRecue: { url: string; init: RequestInit } | undefined;
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      requeteRecue = { url, init };
      return new Response(null, { status: 204 });
    });

    await expect(revoquerLienDepot("p1")).resolves.toBeUndefined();
    expect(requeteRecue?.url).toBe("http://localhost:8000/api/v1/personnes/p1/lien-depot");
    expect(requeteRecue?.init.method).toBe("DELETE");
  });
});

/* La lecture des pièces propose, le CGP tranche. Trois appels
   authentifiés ordinaires, sur les routes `propositions-extraction`. */

describe("urlPubliqueDepot", () => {
  it("compose l'URL complète depuis l'origine de la page courante", () => {
    // jsdom sert les tests depuis http://localhost:3000 : l'assertion se
    // fonde sur window.location.origin, pas sur une valeur en dur.
    expect(urlPubliqueDepot("/depot/jeton-x")).toBe(
      `${window.location.origin}/depot/jeton-x`,
    );
  });
});
