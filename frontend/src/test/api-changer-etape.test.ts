/**
 * Le commentaire saisi doit atteindre le corps JSON
 * réellement envoyé au serveur par changerEtape, pas seulement l'argument
 * reçu par le composant (celui-là est déjà couvert par
 * crm-commentaire-etape.test.tsx, mais rien ne garantit qu'il traverse le
 * dernier maillon du câblage).
 */
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

import { changerEtape } from "@/lib/api";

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

describe("changerEtape : transmission du commentaire au réseau", () => {
  it("porte le compte rendu saisi dans le corps JSON de la requête", async () => {
    const fetchMock = vi.fn(async (_url: string, _options: RequestInit) => reponseOk());
    vi.stubGlobal("fetch", fetchMock);

    await changerEtape("p1", {
      etape_cible: "r1",
      date_rdv: "2026-08-13",
      heure_rdv: null,
      commentaire: "Bilan fait.",
    });

    const [, options] = fetchMock.mock.calls[0];
    expect(JSON.parse(options.body as string)).toMatchObject({ commentaire: "Bilan fait." });
  });

  it("porte l'absence de commentaire (null) dans le corps JSON de la requête", async () => {
    const fetchMock = vi.fn(async (_url: string, _options: RequestInit) => reponseOk());
    vi.stubGlobal("fetch", fetchMock);

    await changerEtape("p1", {
      etape_cible: "r1",
      date_rdv: "2026-08-13",
      heure_rdv: null,
      commentaire: null,
    });

    const [, options] = fetchMock.mock.calls[0];
    expect(JSON.parse(options.body as string)).toMatchObject({ commentaire: null });
  });
});
