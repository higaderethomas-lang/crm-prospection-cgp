/**
 * Les onglets du CRM suivent le tunnel, une affaire signée
 * precede la relation client.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import CRM from "@/pages/CRM";

/* SANS JETON, AUCUNE REQUÊTE NE PART (`lib/api-core.ts`) : ce test ne juge
   que l'ordre des onglets et ne double aucun client d'API. Avec le jeton
   factice de `garde-fetch.ts`, ses quinze lectures fuiraient sur le réseau
   après la fin du test. */
vi.mock("@/lib/auth", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth")>()),
  jetonAcces: async () => null,
}));

function renderCRM() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/crm"]}>
        <CRM />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("CRM, ordre des onglets", () => {
  it("Leads, Prospects, Pipe commercial : les affaires ne font pas partie du périmètre", () => {
    renderCRM();
    // Les compteurs affichent "-" tant que la donnée n'est pas chargée (pas
    // de mock réseau ici) : le suffixe retiré couvre chiffre et placeholder.
    const onglets = screen
      .getAllByRole("tab")
      .map((n) => n.textContent?.replace(/[\d-]+$/, "").trim());
    expect(onglets).toEqual([
      "Leads",
      "Prospects",
      "Pipe commercial",
    ]);
  });
});
