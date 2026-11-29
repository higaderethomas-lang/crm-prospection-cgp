/**
 * Le pipe sur cinq étapes, R-1 à Rsign, et les appels de la sortie signée :
 * les libellés, l'adjacence du glisser-déposer, et les formes envoyées au
 * serveur (kanban, signature, filtre des dossiers signés).
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { ETAPES_ORDRE, ETAPES_PROSPECT, LIBELLES_ETAPE } from "@/lib/api-types";
import { ETAPES_AVEC_BUSINESS, etapeAdjacente, libelleCourtEtape } from "@/lib/pipe";
import { kanban, listerProspects, signerProspect } from "@/lib/api";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

afterEach(() => {
  vi.unstubAllGlobals();
});

function espion(corps: unknown, status = 200) {
  const appels: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    appels.push({ url, init });
    return new Response(JSON.stringify(corps), { status, headers: { "Content-Type": "application/json" } });
  });
  return appels;
}

describe("les cinq étapes", () => {
  it("R-1, R0, R1, R2, Rsign dans cet ordre", () => {
    expect(ETAPES_ORDRE).toEqual(["r_moins_1", "r0", "r1", "r2", "r_sign"]);
    expect(ETAPES_ORDRE.map(libelleCourtEtape)).toEqual(["R-1", "R0", "R1", "R2", "Rsign"]);
    expect(LIBELLES_ETAPE.r2).toMatch(/^R2/);
    expect(LIBELLES_ETAPE.r_sign).toMatch(/^Rsign/);
  });

  it("on entre dans le pipe en R0, R1 ou R2, jamais en R-1 ni en Rsign", () => {
    expect(ETAPES_PROSPECT).toEqual(["r0", "r1", "r2"]);
  });

  it("le business potentiel se saisit de R0 à Rsign", () => {
    expect(ETAPES_AVEC_BUSINESS).toEqual(["r0", "r1", "r2", "r_sign"]);
  });

  it("R2 et Rsign sont adjacentes dans les deux sens", () => {
    expect(etapeAdjacente("r1", "r2")).toBe("forward");
    expect(etapeAdjacente("r2", "r_sign")).toBe("forward");
    expect(etapeAdjacente("r_sign", "r2")).toBe("backward");
    expect(etapeAdjacente("r1", "r_sign")).toBeNull();
  });
});

describe("les appels du pipe", () => {
  it("le kanban passe les filtres sous leurs noms serveur", async () => {
    const appels = espion({ etapes: [], totaux: {} });
    await kanban({ recherche: "dupont", date_debut: "2000-01-01", date_fin: "2000-12-31" });
    expect(appels[0].url).toMatch(/\/crm\/kanban\?/);
    expect(appels[0].url).toContain("recherche=dupont");
    expect(appels[0].url).toContain("date_debut=2000-01-01");
    expect(appels[0].url).toContain("date_fin=2000-12-31");
  });

  it("la signature poste la date et le commentaire", async () => {
    const appels = espion({ id: "p1", statut_opportunite: "signee" });
    await signerProspect("p1", { date_signature: "2000-03-15", commentaire: "Dossier complet" });
    expect(appels[0].url).toMatch(/\/prospects\/p1\/signature$/);
    expect(appels[0].init?.method).toBe("POST");
    expect(JSON.parse(String(appels[0].init?.body))).toEqual({
      date_signature: "2000-03-15", commentaire: "Dossier complet",
    });
  });

  it("le filtre « Signés » demande signes=true", async () => {
    const appels = espion({ elements: [], total: 0, page: 1, par_page: 25 });
    await listerProspects({ signes: true });
    expect(appels[0].url).toContain("signes=true");
  });
});
