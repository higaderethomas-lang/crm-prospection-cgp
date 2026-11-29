/**
 * Recherche globale, palette de commande.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

import { rechercherCrm } from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function reponseOk(corps: unknown) {
  return new Response(JSON.stringify(corps), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("rechercherCrm", () => {
  it("transmet q en paramètre de requête", async () => {
    const fetchMock = vi.fn(async (_url: string, _options: RequestInit) => reponseOk({ elements: [] }));
    vi.stubGlobal("fetch", fetchMock);

    await rechercherCrm("chevalier");

    const [url] = fetchMock.mock.calls[0];
    expect(url as string).toContain("/crm/recherche?q=chevalier");
  });
});
