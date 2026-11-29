/**
 * Téléchargement du PDF d'un document réglementaire.
 *
 * Un bouton « Télécharger le PDF » ne doit rien ouvrir du tout : il n'y a
 * donc pas de fenêtre à sauver des bloqueurs (qui annulent un `window.open`
 * posé après un `await`). Ce que ce fichier tient :
 *
 * - **le blob est bien celui du serveur** (mesuré par sa taille, pas supposé) ;
 * - **le corps d'erreur de l'API remonte au conseiller** : « Storage en
 *   maintenance, réessaie » ne doit pas arriver sous le message d'un 500 ;
 * - **le nom du fichier est celui du serveur**, qui porte le type du document,
 *   le client et la date.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { jetonAccesMock } = vi.hoisted(() => ({
  jetonAccesMock: vi.fn(async () => "jeton-de-test"),
}));
vi.mock("@/lib/auth", () => ({ jetonAcces: jetonAccesMock }));

import { telechargerPdfDocument } from "@/lib/api-reglementaire";

let cliquees: HTMLAnchorElement[] = [];
let ouvrirFenetre: ReturnType<typeof vi.fn>;
let blobRecu: Blob | undefined;

beforeEach(() => {
  cliquees = [];
  blobRecu = undefined;
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    cliquees.push(this);
  });
  ouvrirFenetre = vi.fn();
  vi.stubGlobal("open", ouvrirFenetre);
  // On capture le blob au lieu de l'ignorer : sans ça, `createObjectURL`
  // rendrait « blob:pdf » quoi qu'on lui passe, et supprimer le
  // `await reponse.blob()` du module laisserait ce test vert. C'est
  // exactement ce trou qui avait laissé passer le blob « [object Blob] ».
  vi.stubGlobal("URL", {
    ...URL,
    createObjectURL: (b: Blob) => {
      blobRecu = b;
      return "blob:pdf";
    },
    revokeObjectURL: vi.fn(),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("telechargerPdfDocument", () => {
  it("pose le fichier sans rien ouvrir, sous le nom du serveur", async () => {
    // Corps en chaîne et pas `new Blob([...])` : `Response` vient de Node
    // (undici), `Blob` de l'environnement de test. Le Blob de jsdom n'a JAMAIS
    // eu `.stream()`, v30 comprise ; jusqu'à la 26 il n'avait pas non plus
    // `.arrayBuffer()`, donc undici ne le reconnaissait pas comme blob et le
    // convertissait en chaîne : `reponse.blob()` rendait un blob contenant
    // littéralement « [object Blob] », et personne ne le voyait. Une chaîne ne
    // vient d'aucun realm : elle règle les deux d'un coup.
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response("%PDF", {
          status: 200,
          headers: {
            "Content-Disposition":
              'attachment; filename="bilan-patrimonial-camille-roux-2026-08-25.pdf"',
          },
        }),
    );

    await telechargerPdfDocument("d1");

    expect(ouvrirFenetre).not.toHaveBeenCalled();
    expect(cliquees).toHaveLength(1);
    expect(cliquees[0].download).toBe(
      "bilan-patrimonial-camille-roux-2026-08-25.pdf",
    );
    expect(cliquees[0].getAttribute("href")).toBe("blob:pdf");
    // Taille et pas contenu : depuis Node 26, `Response.blob()` d'undici
    // construit le blob avec le `Blob` GLOBAL, donc celui de jsdom ici, qui
    // n'a ni `.text()` ni `.arrayBuffer()` (v24). Même garantie par la
    // taille : réponse brute ou chaîne n'auraient pas `size === 4`.
    expect(blobRecu?.size).toBe("%PDF".length);
  });

  it("erreur serveur : propage et ne télécharge rien", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 500 }));

    await expect(telechargerPdfDocument("d1")).rejects.toThrow();
    expect(cliquees).toHaveLength(0);
  });

  /* Le corps d'erreur de l'API est la seule façon de distinguer
     "Storage en maintenance, réessaie" d'un vrai plantage. */
  it("erreur serveur : porte le code et le message du corps", async () => {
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

    await expect(telechargerPdfDocument("d1")).rejects.toMatchObject({
      status: 503,
      code: "stockage_indisponible",
      message: "Stockage des documents momentanément indisponible.",
    });
  });

  it("corps d'erreur illisible : repli sur le message d'appel", async () => {
    vi.stubGlobal(
      "fetch",
      async () => new Response("<html>502 Bad Gateway</html>", { status: 502 }),
    );

    await expect(telechargerPdfDocument("d1")).rejects.toMatchObject({
      status: 502,
      code: "pdf_indisponible",
    });
  });

  it("sans nom annoncé par le serveur, un repli lisible", async () => {
    vi.stubGlobal("fetch", async () => new Response("%PDF", { status: 200 }));

    await telechargerPdfDocument("d1");

    expect(cliquees[0].download).toBe("document.pdf");
  });
});
