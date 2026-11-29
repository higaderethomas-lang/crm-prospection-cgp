/**
 * Le journal de la fiche fusionne interactions, rendez-vous,
 * changements d'étape, signature et événements d'affaire : les gestes qui
 * écrivent une de ces sources doivent aussi invalider clesCrm.journal(),
 * sinon la fiche ouverte garde un journal périmé.
 */
import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

const ajouterInteraction = vi.fn().mockResolvedValue({});
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    ajouterInteraction: (id: string, corps: unknown) => ajouterInteraction(id, corps),
  };
});

import { useAjouterInteraction } from "@/hooks/useCrm";

function harnais() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { spy, wrapper };
}

const clesInvalidees = (spy: ReturnType<typeof vi.spyOn>) =>
  spy.mock.calls.map(([filtre]) =>
    JSON.stringify((filtre as { queryKey?: unknown })?.queryKey),
  );

describe("invalidations du journal", () => {
  it("ajouter une interaction invalide aussi le journal de la personne", async () => {
    const { spy, wrapper } = harnais();
    const { result } = renderHook(() => useAjouterInteraction(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync({ personneId: "p1", texte: "note" });
    });

    expect(clesInvalidees(spy)).toContain(JSON.stringify(["crm", "journal", "p1"]));
  });
});
