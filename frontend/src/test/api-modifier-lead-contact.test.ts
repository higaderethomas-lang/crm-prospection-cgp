/**
 * Email et téléphone sont éditables. Ce test
 * couvre le dernier maillon du câblage (le corps JSON réellement envoyé),
 * comme api-changer-etape.test.ts le fait pour le commentaire d'étape.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

import { modifierLead } from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function reponseOk() {
  return new Response(JSON.stringify({}), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("modifierLead : transmission d'email et téléphone", () => {
  it("porte les valeurs saisies dans le corps JSON", async () => {
    const fetchMock = vi.fn(async (_url: string, _options: RequestInit) => reponseOk());
    vi.stubGlobal("fetch", fetchMock);

    await modifierLead("l1", { email: "a@exemple.fr", telephone: "06 10 20 30 40" });

    const [, options] = fetchMock.mock.calls[0];
    expect(JSON.parse(options.body as string)).toMatchObject({
      email: "a@exemple.fr",
      telephone: "06 10 20 30 40",
    });
  });

  it("porte l'effacement (null) dans le corps JSON", async () => {
    const fetchMock = vi.fn(async (_url: string, _options: RequestInit) => reponseOk());
    vi.stubGlobal("fetch", fetchMock);

    await modifierLead("l1", { email: null, telephone: null });

    const [, options] = fetchMock.mock.calls[0];
    expect(JSON.parse(options.body as string)).toMatchObject({ email: null, telephone: null });
  });
});
