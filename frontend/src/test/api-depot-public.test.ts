/**
 * Client d'API public du portail de dépôt : le seul module
 * d'API du front qui parle au serveur sans authentification. Les tests
 * verrouillent les trois garanties qui le séparent d'api-core :
 * - le module ne DÉPEND ni d'api-core ni de lib/auth (sinon la chaîne
 *   d'import atteindrait le client d'authentification, qui touche
 *   localStorage au chargement : page blanche dans une webview qui
 *   bloque le stockage, Gmail en tête). Les deux mocks ci-dessous
 *   explosent si un import les atteint, et ce fichier tourne dans le
 *   projet vitest `node`, sans localStorage ;
 * - aucun jeton d'authentification ne part (la page est publique, le client final
 *   n'a pas de compte : un Bearer du CGP ici serait une fuite) ;
 * - aucune redirection vers /login : un lien mort rend son erreur plate,
 *   l'écran public la traite lui-même.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => {
  throw new Error("api-depot-public ne doit jamais dépendre de lib/auth");
});
vi.mock("@/lib/api-core", () => {
  throw new Error("api-depot-public ne doit jamais dépendre d'api-core");
});

import {
  deposerPieceDepot,
  ErreurDepotApi,
  estRefusDePiece,
  lireVueDepot,
  messageDepot,
  MESSAGE_CHARGEMENT,
  MESSAGE_LIEN_INVALIDE,
  type VueDepot,
} from "@/lib/api-depot-public";

function vueDepot(surcharges: Partial<VueDepot> = {}): VueDepot {
  return {
    prenom: "Camille",
    pieces_attendues: [
      { type: "piece_identite", libelle_client: "Votre pièce d'identité en cours de validité (recto-verso)" },
    ],
    pieces_recues: [
      { nom_fichier: "avis.pdf", type_piece: "avis_imposition", deposee_le: "2026-08-13T10:00:00Z" },
    ],
    // L'état du formulaire (l'état seul, rien ne redescend côté public) et
    // la définition, vides ici.
    formulaire: { coordonnees_soumises_le: null },
    ...surcharges,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("indépendance du module", () => {
  it("s'importe sans jamais atteindre lib/auth ni api-core", async () => {
    // Les vi.mock d'en-tête explosent au premier import qui les atteint :
    // arriver ici prouve que la chaîne d'import du module est propre, et
    // ce fichier tourne dans le projet vitest node, sans localStorage.
    const module = await import("@/lib/api-depot-public");
    expect(module.lireVueDepot).toBeTypeOf("function");
  });

  it("messageDepot rend le message serveur d'une ErreurDepotApi, le défaut sinon", () => {
    const erreur = new ErreurDepotApi(413, "fichier_trop_lourd", "Trop lourd.");
    expect(messageDepot(erreur, "défaut")).toBe("Trop lourd.");
    expect(messageDepot(new Error("interne"), "défaut")).toBe("défaut");
  });
});

describe("lireVueDepot", () => {
  it("appelle GET /depot/{jeton} sans jeton d'authentification", async () => {
    let requeteRecue: { url: string; init?: RequestInit } | undefined;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      requeteRecue = { url, init };
      return new Response(JSON.stringify(vueDepot()), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const vue = await lireVueDepot("jeton-x");

    expect(requeteRecue?.url).toBe("http://localhost:8000/api/v1/depot/jeton-x");
    const entetes = (requeteRecue?.init?.headers ?? {}) as Record<string, string>;
    expect(Object.keys(entetes)).not.toContain("Authorization");
    // La garantie forte est structurelle : lib/auth n'est même pas
    // importable d'ici (mocks d'en-tête qui explosent).
    expect(vue.prenom).toBe("Camille");
    expect(vue.pieces_attendues).toHaveLength(1);
    expect(vue.pieces_recues[0].nom_fichier).toBe("avis.pdf");
  });

  it("404 : propage le code lien_invalide et le message serveur, sans redirection", async () => {
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({
            erreur: { code: "lien_invalide", message: MESSAGE_LIEN_INVALIDE },
          }),
          { status: 404, headers: { "Content-Type": "application/json" } },
        ),
    );

    await expect(lireVueDepot("jeton-mort")).rejects.toMatchObject({
      status: 404,
      code: "lien_invalide",
      message: MESSAGE_LIEN_INVALIDE,
    });
  });

  // Le message du lien mort est réservé au 404 : une panne (proxy, 500)
  // qui se déguiserait en lien mort ferait régénérer au CGP un lien déjà
  // parti par mail.
  it("panne hors 404 (proxy en HTML) : message de panne, jamais celui du lien mort", async () => {
    vi.stubGlobal(
      "fetch",
      async () => new Response("<html>502 Bad Gateway</html>", { status: 502 }),
    );

    await expect(lireVueDepot("jeton-x")).rejects.toMatchObject({
      status: 502,
      code: "erreur_http",
      message: MESSAGE_CHARGEMENT,
    });
  });

  it("404 au corps illisible : repli sur le message unique du lien mort", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 404 }));

    await expect(lireVueDepot("jeton-x")).rejects.toMatchObject({
      status: 404,
      code: "erreur_http",
      message: MESSAGE_LIEN_INVALIDE,
    });
  });
});

describe("deposerPieceDepot", () => {
  it("envoie le fichier en multipart, type choisi compris, sans jeton ni Content-Type", async () => {
    let requeteRecue: { url: string; init: RequestInit } | undefined;
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      requeteRecue = { url, init };
      return new Response(JSON.stringify({ recu: true, deja_presente: false }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      });
    });

    const fichier = new File(["contenu"], "cni.pdf", { type: "application/pdf" });
    const reponse = await deposerPieceDepot("jeton-x", fichier, "piece_identite");

    expect(requeteRecue?.url).toBe("http://localhost:8000/api/v1/depot/jeton-x/pieces");
    expect(requeteRecue?.init.method).toBe("POST");
    const corps = requeteRecue?.init.body as FormData;
    expect(corps).toBeInstanceOf(FormData);
    expect(corps.get("file")).toBe(fichier);
    expect(corps.get("type_piece")).toBe("piece_identite");
    // Le navigateur écrit lui-même la frontière multipart, et aucun jeton
    // ne part : la page est publique.
    const entetes = (requeteRecue?.init.headers ?? {}) as Record<string, string>;
    expect(Object.keys(entetes)).not.toContain("Content-Type");
    expect(Object.keys(entetes)).not.toContain("Authorization");
    expect(reponse).toEqual({ recu: true, deja_presente: false });
  });

  it("sans type choisi : le champ type_piece ne part pas du tout", async () => {
    let corpsRecu: FormData | undefined;
    vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
      corpsRecu = init.body as FormData;
      return new Response(JSON.stringify({ recu: true, deja_presente: false }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      });
    });

    const fichier = new File(["contenu"], "cni.pdf", { type: "application/pdf" });
    await deposerPieceDepot("jeton-x", fichier, null);

    expect(corpsRecu?.has("type_piece")).toBe(false);
  });

  it("une pièce déjà reçue rend deja_presente sans erreur", async () => {
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(JSON.stringify({ recu: true, deja_presente: true }), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
    );

    const fichier = new File(["contenu"], "cni.pdf", { type: "application/pdf" });
    const reponse = await deposerPieceDepot("jeton-x", fichier, null);

    expect(reponse.deja_presente).toBe(true);
  });

  // Les trois refus du portail : trop lourd (413), format refusé (415),
  // plafond de pièces ou de requêtes (429). Le message serveur porte la
  // phrase à montrer au client, il doit traverser tel quel.
  it.each([
    [413, "Fichier trop lourd : 25 Mo maximum par document."],
    [415, "Format non accepté : envoyez un PDF ou une photo (JPEG, PNG)."],
    [429, "Le nombre maximal de documents pour ce lien est atteint."],
  ])("erreur %i : porte le message serveur", async (status, message) => {
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({ erreur: { code: "refus", message } }),
          { status, headers: { "Content-Type": "application/json" } },
        ),
    );

    const fichier = new File(["contenu"], "piece.pdf", { type: "application/pdf" });
    await expect(deposerPieceDepot("jeton-x", fichier, null)).rejects.toMatchObject({
      status,
      message,
    });
  });

  it("corps d'erreur illisible (413 du proxy) : repli sur « envoi impossible »", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 413 }));

    const fichier = new File(["contenu"], "piece.pdf", { type: "application/pdf" });
    await expect(deposerPieceDepot("jeton-x", fichier, null)).rejects.toMatchObject({
      status: 413,
      code: "erreur_http",
      message: "envoi impossible",
    });
  });
});

describe("erreurs en forme plate", () => {
  it("lit le message MBK d'un refus plat du portail (415)", async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(
        JSON.stringify({
          code: "type_fichier_refuse",
          message:
            "Ce type de fichier n'est pas accepté : envoyez un PDF ou une photo (JPEG ou PNG).",
        }),
        { status: 415, headers: { "Content-Type": "application/json" } },
      ),
    );
    await expect(
      deposerPieceDepot("jeton-x", new File(["x"], "cv.docx")),
    ).rejects.toMatchObject({
      code: "type_fichier_refuse",
      message:
        "Ce type de fichier n'est pas accepté : envoyez un PDF ou une photo (JPEG ou PNG).",
    });
  });

  // Contrôle de conformité au dépôt : la seule clé qui
  // s'ajoute à la forme plate, et le seul refus que le client corrige en
  // changeant de fichier (pas en retentant le même).
  it("un refus de conformité (422) porte son verdict et son message", async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(
        JSON.stringify({
          code: "piece_refusee",
          message:
            "Votre pièce d'identité a expiré le 12/03/2024 : déposez une pièce en cours de validité.",
          verdict: "cni_expiree",
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    const echec = await deposerPieceDepot(
      "jeton-x",
      new File(["x"], "cni.pdf"),
    ).catch((e: unknown) => e);

    expect(echec).toMatchObject({
      status: 422,
      code: "piece_refusee",
      message:
        "Votre pièce d'identité a expiré le 12/03/2024 : déposez une pièce en cours de validité.",
      verdict: "cni_expiree",
    });
    expect(estRefusDePiece(echec)).toBe(true);
  });

  it("une panne n'est pas un refus de pièce : le fichier se retente tel quel", async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(
        JSON.stringify({
          code: "depot_indisponible",
          message: "Le dépôt est momentanément indisponible. Réessayez dans quelques minutes.",
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    const echec = await deposerPieceDepot(
      "jeton-x",
      new File(["x"], "cni.pdf"),
    ).catch((e: unknown) => e);

    expect(estRefusDePiece(echec)).toBe(false);
    expect((echec as ErreurDepotApi).verdict).toBeUndefined();
  });

  it("lit encore l'enveloppe d'erreur imbriquée en repli", async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(
        JSON.stringify({ erreur: { code: "introuvable", message: "Ressource introuvable." } }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      ),
    );
    await expect(lireVueDepot("jeton-x")).rejects.toMatchObject({
      code: "introuvable",
      message: "Ressource introuvable.",
    });
  });
});
