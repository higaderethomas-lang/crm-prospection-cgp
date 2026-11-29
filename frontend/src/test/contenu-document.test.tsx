/**
 * Le contenu d'un document se lit document par document : la liste d'une fiche ne porte plus le HTML (~580 Ko par
 * document composé), il se lit au besoin, et pas du tout s'il est déjà là.
 */
import { describe, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { useContenuDocument } from "@/hooks/useContenuDocument";
import * as apiReglementaire from "@/lib/api-reglementaire";

function enveloppe() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

const DOC = { id: "d1", contenu_html: null } as unknown as apiReglementaire.DocumentGenere;

describe("useContenuDocument", () => {
  it("lit le document quand la liste n'en porte pas le contenu", async () => {
    const lire = vi
      .spyOn(apiReglementaire, "lireDocumentGenere")
      .mockResolvedValue({ ...DOC, contenu_html: "<p>DER</p>" });
    const { result } = renderHook(() => useContenuDocument("p1", DOC), { wrapper: enveloppe() });
    await waitFor(() => expect(result.current).toBe("<p>DER</p>"));
    expect(lire).toHaveBeenCalledWith("d1");
  });

  it("ne lit rien replié, ni quand le contenu est déjà là", () => {
    const lire = vi.spyOn(apiReglementaire, "lireDocumentGenere");
    renderHook(() => useContenuDocument("p1", DOC, false), { wrapper: enveloppe() });
    const { result } = renderHook(
      () => useContenuDocument("p1", { ...DOC, contenu_html: "<p>là</p>" }),
      { wrapper: enveloppe() },
    );
    expect(result.current).toBe("<p>là</p>");
    expect(lire).not.toHaveBeenCalled();
  });
});
