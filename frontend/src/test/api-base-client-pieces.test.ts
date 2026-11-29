/**
 * `televerserPiece` et `ouvrirPiece` (api-base-client.ts) sont la copie du
 * patron d'ouverture des documents réglementaires (cf.
 * api-reglementaire-pdf.test.ts) : mêmes garanties à couvrir, sans quoi rien
 * n'empêche une régression sur l'ordre `open`/`fetch` ou sur les en-têtes
 * multipart de passer `tsc` + `vitest` + `build` sans une seule alerte.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const { jetonAccesMock } = vi.hoisted(() => ({
  jetonAccesMock: vi.fn(async () => "jeton-de-test"),
}));
vi.mock("@/lib/auth", () => ({ jetonAcces: jetonAccesMock }));

import { ouvrirPiece, televerserPiece, type Piece } from "@/lib/api-base-client";

function piece(surcharges: Partial<Piece> = {}): Piece {
  return {
    id: "piece1",
    type: "piece_identite",
    nom_fichier: "cni.pdf",
    taille_octets: 182933,
    mime: "application/pdf",
    televerse_le: "2026-08-12T10:00:00Z",
    televerse_par_nom: "Marie Durand",
    ...surcharges,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("televerserPiece", () => {
  it("envoie un FormData avec le jeton, sans Content-Type posé à la main", async () => {
    let requeteRecue: { url: string; init: RequestInit } | undefined;
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      requeteRecue = { url, init };
      return new Response(JSON.stringify(piece()), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      });
    });

    const fichier = new File(["contenu"], "cni.pdf", { type: "application/pdf" });
    await televerserPiece("p1", "piece_identite", fichier);

    expect(requeteRecue?.url).toBe("http://localhost:8000/api/v1/personnes/p1/pieces");
    expect(requeteRecue?.init.method).toBe("POST");
    expect(requeteRecue?.init.body).toBeInstanceOf(FormData);
    const corps = requeteRecue?.init.body as FormData;
    expect(corps.get("type")).toBe("piece_identite");
    expect(corps.get("fichier")).toBe(fichier);

    // Le navigateur doit écrire lui-même la frontière multipart : un
    // `Content-Type` posé à la main (fixe, sans frontière) casse tous les
    // dépôts en production sans qu'aucun test ne le voie si cette assertion
    // manque.
    const entetes = requeteRecue?.init.headers as Record<string, string>;
    expect(Object.keys(entetes)).not.toContain("Content-Type");
    expect(entetes.Authorization).toBe("Bearer jeton-de-test");
  });

  it("succès : rend la pièce créée", async () => {
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(JSON.stringify(piece({ id: "p2" })), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
    );

    const fichier = new File(["contenu"], "cni.pdf", { type: "application/pdf" });
    const resultat = await televerserPiece("p1", "piece_identite", fichier);

    expect(resultat.id).toBe("p2");
  });

  /* Corps d'erreur de l'API : seule façon de distinguer un 422
     applicatif (type ou taille refusés) d'un 503 Storage. */
  it("erreur serveur : porte le code, le message et les détails du corps", async () => {
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({
            erreur: {
              code: "champs_invalides",
              message: "Type de fichier non accepté.",
              details: { mime: "text/plain" },
            },
          }),
          { status: 422, headers: { "Content-Type": "application/json" } },
        ),
    );

    const fichier = new File(["contenu"], "notes.txt", { type: "text/plain" });
    await expect(televerserPiece("p1", "autre", fichier)).rejects.toMatchObject({
      status: 422,
      code: "champs_invalides",
      message: "Type de fichier non accepté.",
      details: { mime: "text/plain" },
    });
  });

  it("corps d'erreur illisible (413 du proxy, corps vide) : repli générique", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 413 }));

    const fichier = new File(["contenu"], "cni.pdf", { type: "application/pdf" });
    await expect(televerserPiece("p1", "piece_identite", fichier)).rejects.toMatchObject({
      status: 413,
      code: "erreur_http",
      message: "Erreur lors du dépôt de la pièce.",
    });
  });
});

describe("ouvrirPiece", () => {
  it("ouvre la fenêtre avant le fetch, puis la fait naviguer vers le blob", async () => {
    // `jetonAcces` entre dans le même relevé d'ordre que `open`/`fetch` :
    // sans ça, remonter `await jetonAcces()` au-dessus de `window.open` ne
    // changerait pas l'ordre relatif open/fetch et cette régression (celle
    // qui a coûté b6536cb sur le PDF réglementaire) passerait inaperçue.
    const ordre: string[] = [];
    jetonAccesMock.mockImplementationOnce(async () => {
      ordre.push("jeton");
      return "jeton-de-test";
    });
    const fenetre = { location: { href: "" }, close: vi.fn() };
    const open = vi.fn(() => {
      ordre.push("open");
      return fenetre as unknown as Window;
    });
    vi.stubGlobal("open", open);
    // Corps en chaîne et pas `new Blob([...])` : `Response` vient de Node
    // (undici), `Blob` de l'environnement de test. Le Blob de jsdom n'a JAMAIS
    // eu `.stream()`, v30 comprise ; jusqu'à la 26 il n'avait pas non plus
    // `.arrayBuffer()`, donc undici ne le reconnaissait pas comme blob et le
    // convertissait en chaîne : `reponse.blob()` rendait un blob contenant
    // littéralement « [object Blob] », et personne ne le voyait. Depuis la 29
    // il a `.arrayBuffer()`, ce qui suffit à undici pour le croire blob-like
    // et appeler `.stream()`, d'où le `object.stream is not a function`. Une
    // chaîne ne vient d'aucun realm : elle règle les deux d'un coup.
    vi.stubGlobal("fetch", async () => {
      ordre.push("fetch");
      return new Response("contenu", { status: 200 });
    });
    // On capture le blob au lieu de l'ignorer : sans ça, `createObjectURL`
    // rendrait « blob:piece » quoi qu'on lui passe, et supprimer le
    // `await reponse.blob()` du module laisserait ce test vert. C'est
    // exactement ce trou qui avait laissé passer le blob « [object Blob] ».
    let blobRecu: Blob | undefined;
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: (b: Blob) => {
        blobRecu = b;
        return "blob:piece";
      },
      revokeObjectURL: vi.fn(),
    });

    await ouvrirPiece(piece());

    expect(ordre).toEqual(["open", "jeton", "fetch"]);
    expect(open).toHaveBeenCalledWith("", "_blank");
    expect(fenetre.location.href).toBe("blob:piece");
    expect(fenetre.close).not.toHaveBeenCalled();
    // `Response.blob()` d'undici rend un `Blob` de node:buffer, pas le `Blob`
    // GLOBAL (celui de jsdom sous vitest) : `toBeInstanceOf(Blob)` y est donc
    // toujours faux, mesure faite. Il porte bien `.text()`, et le contenu est
    // la garantie forte : ni la réponse brute ni une chaîne ne rendraient "contenu".
    expect(await blobRecu?.text()).toBe("contenu");
  });

  it("erreur serveur : referme la fenêtre et propage", async () => {
    const fenetre = { location: { href: "" }, close: vi.fn() };
    vi.stubGlobal("open", () => fenetre as unknown as Window);
    vi.stubGlobal("fetch", async () => new Response(null, { status: 500 }));

    await expect(ouvrirPiece(piece())).rejects.toThrow();
    expect(fenetre.close).toHaveBeenCalledOnce();
  });

  it("erreur serveur : porte le code et le message du corps", async () => {
    const fenetre = { location: { href: "" }, close: vi.fn() };
    vi.stubGlobal("open", () => fenetre as unknown as Window);
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({
            erreur: {
              code: "stockage_indisponible",
              message: "Stockage des documents momentanément indisponible.",
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } },
        ),
    );

    await expect(ouvrirPiece(piece())).rejects.toMatchObject({
      status: 503,
      code: "stockage_indisponible",
      message: "Stockage des documents momentanément indisponible.",
    });
  });

  it("corps d'erreur illisible : repli sur un message générique", async () => {
    const fenetre = { location: { href: "" }, close: vi.fn() };
    vi.stubGlobal("open", () => fenetre as unknown as Window);
    vi.stubGlobal(
      "fetch",
      async () => new Response("<html>502 Bad Gateway</html>", { status: 502 }),
    );

    await expect(ouvrirPiece(piece())).rejects.toMatchObject({
      status: 502,
      code: "erreur_http",
    });
  });

  it("fenêtre bloquée par le navigateur : erreur explicite", async () => {
    vi.stubGlobal("open", () => null);
    vi.stubGlobal("fetch", async () => new Response("contenu", { status: 200 }));

    await expect(ouvrirPiece(piece())).rejects.toThrow(/fen[êe]tres surgissantes/);
  });

  it("appelle le jeton d'authentification en en-tête Bearer", async () => {
    let entetesRecus: Record<string, string> | undefined;
    const fenetre = { location: { href: "" }, close: vi.fn() };
    vi.stubGlobal("open", () => fenetre as unknown as Window);
    vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
      entetesRecus = init.headers as Record<string, string>;
      return new Response("contenu", { status: 200 });
    });
    vi.stubGlobal("URL", { ...URL, createObjectURL: () => "blob:piece", revokeObjectURL: vi.fn() });

    await ouvrirPiece(piece());

    expect(entetesRecus?.Authorization).toBe("Bearer jeton-de-test");
  });
});
