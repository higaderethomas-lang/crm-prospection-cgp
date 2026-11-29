/**
 * Le noyau `fetch` du front devant une réponse qu'il ne sait pas lire.
 *
 * Un proxy ou un répartiteur de charge qui répond à la place de l'API rend un
 * **200** dont le corps est une page HTML. `JSON.parse` échouait, `corps`
 * retombait à `undefined`, la réponse était `ok`, et `requete` rendait
 * `undefined` sans lever. En aval, `requeteFonds.data?.elements ?? []` en
 * faisait une liste vide et `/gamme` affichait « Aucun fonds trouvé. » et
 * « 0 fonds » : la gamme cabinet présentée exactement comme un filtre sans
 * résultat, sans toast ni bandeau.
 *
 * Ce fichier tient les deux moitiés de la correction : le cas illisible lève,
 * et **rien d'autre ne bouge**. C'est le noyau des quatre périmètres, il rend
 * sur les écrans de tout le monde ; un 204, un 200 vide, un 200 valide et un
 * 500 doivent se comporter exactement comme avant.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, requete } from "@/lib/api-core";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

/** La page qu'un répartiteur de charge renvoie à la place de l'API. */
const PAGE_PROXY = "<!doctype html><html><body>502 Bad Gateway</body></html>";

function reponse(corps: string | null, status = 200) {
  return new Response(corps, { status });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("requete : un corps illisible est une erreur, jamais une réponse vide", () => {
  it("200 dont le corps est du HTML : lève au lieu de rendre undefined", async () => {
    vi.stubGlobal("fetch", async () => reponse(PAGE_PROXY));
    await expect(requete("/fonds")).rejects.toBeInstanceOf(ApiError);
  });

  it("le motif est nommé et le message est affichable en français", async () => {
    vi.stubGlobal("fetch", async () => reponse(PAGE_PROXY));
    await expect(requete("/fonds")).rejects.toMatchObject({
      status: 200,
      code: "reponse_illisible",
    });
    // Le message part dans les toasts branchés sur `ApiError.message`.
    await expect(requete("/fonds")).rejects.toThrow(/n'a pas pu être lue/);
  });

  it("un JSON tronqué compte aussi comme illisible", async () => {
    vi.stubGlobal("fetch", async () => reponse('{"elements": [{"isin": "FR001'));
    await expect(requete("/fonds")).rejects.toMatchObject({ code: "reponse_illisible" });
  });
});

describe("requete : le reste de la couche ne bouge pas", () => {
  it("200 avec un corps JSON valide : la donnée passe", async () => {
    vi.stubGlobal("fetch", async () => reponse(JSON.stringify({ elements: [], total: 0 })));
    await expect(requete("/fonds")).resolves.toEqual({ elements: [], total: 0 });
  });

  it("204 : rend undefined sans lire le corps", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 204 }));
    await expect(requete("/documents/1")).resolves.toBeUndefined();
  });

  it("200 au corps VIDE : rend undefined, ce n'est pas illisible", async () => {
    vi.stubGlobal("fetch", async () => reponse(""));
    await expect(requete("/documents/1")).resolves.toBeUndefined();
  });

  it("500 au format du contrat : le code et le message du serveur, inchangés", async () => {
    vi.stubGlobal("fetch", async () =>
      reponse(
        JSON.stringify({ erreur: { code: "erreur_serveur", message: "Erreur interne" } }),
        500,
      ),
    );
    await expect(requete("/fonds")).rejects.toMatchObject({
      status: 500,
      code: "erreur_serveur",
      message: "Erreur interne",
    });
  });

  it("500 dont le corps est du HTML : reste un erreur_http à 500, pas un reponse_illisible", async () => {
    // La branche d'erreur passe AVANT la levée du corps illisible : c'est le
    // statut du serveur qui compte, et les 18 écrans qui attrapent `ApiError`
    // lisent `status`. Le confondre avec 200 casserait leurs branchements.
    vi.stubGlobal("fetch", async () => reponse(PAGE_PROXY, 500));
    await expect(requete("/fonds")).rejects.toMatchObject({
      status: 500,
      code: "erreur_http",
    });
  });
});
