/**
 * Le badge « Hors pipe » fait entrer dans le pipe.
 *
 * Un foyer ou une société créés arrivent dans Prospects hors pipe : un
 * clic sur « Hors pipe » les met dans le pipe directement, à R-1, R0, R1
 * ou R2.
 *
 * Le badge EST le bouton : il décrivait déjà l'état exactement là où il faut
 * agir. Un bouton de plus à côté aurait fait deux éléments pour une même
 * idée, dans une colonne déjà dense.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const faireEntrerDansLePipe = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    faireEntrerDansLePipe: (id: string, corps: unknown) =>
      faireEntrerDansLePipe(id, corps),
  };
});

import { EntreeDansLePipe } from "@/components/crm/EntreeDansLePipe";

function rendre() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <EntreeDansLePipe personneId="p1" />
    </QueryClientProvider>,
  );
}

/** Radix ouvre sur `pointerdown` et au clavier, jamais sur un `click`
 *  synthétique : jsdom n'a pas de PointerEvent. */
async function choisirEtape(libelle: RegExp) {
  fireEvent.keyDown(screen.getByRole("button", { name: /Hors pipe/ }), {
    key: "Enter",
  });
  const item = await screen.findByRole("menuitem", { name: libelle });
  fireEvent.keyDown(item, { key: "Enter" });
}

beforeEach(() => {
  faireEntrerDansLePipe.mockReset();
  faireEntrerDansLePipe.mockResolvedValue({ id: "p1", etape: "r0" });
});

describe("Entrée dans le pipe depuis le badge", () => {
  it("le badge reste le badge : il dit l'état", () => {
    rendre();
    expect(screen.getByRole("button", { name: /Hors pipe/ })).toBeInTheDocument();
  });

  it("choisir une étape la fait entrer à CETTE étape", async () => {
    rendre();

    await choisirEtape(/R0/);

    await waitFor(() =>
      expect(faireEntrerDansLePipe).toHaveBeenCalledWith("p1", { etape: "r0" }),
    );
  });

  it("R0, R1 et R2 sont proposées, jamais R-1 ni Rsign", async () => {
    /** Le menu ne propose ni R-1 ni Rsign, seulement R0 à R2. On n'entre pas dans
     *  le pipe pour signer : Rsign est l'étape où l'on arrive, pas celle par
     *  laquelle on commence. */
    rendre();
    fireEvent.keyDown(screen.getByRole("button", { name: /Hors pipe/ }), {
      key: "Enter",
    });

    const items = await screen.findAllByRole("menuitem");

    expect(items).toHaveLength(3);
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringContaining("R0"),
      expect.stringContaining("R1"),
      expect.stringContaining("R2"),
    ]);
    expect(items.map((i) => i.textContent).join(" ")).not.toContain("Rsign");
    expect(items.map((i) => i.textContent).join(" ")).not.toContain("R-1");
  });

  it("aucune date n'est envoyée : elle est facultative", async () => {
    /** On range une personne à son étape sans forcément savoir quand on la
     *  reverra. Une date inventée armerait des relances que personne n'a
     *  voulues. */
    rendre();

    await choisirEtape(/R1/);

    await waitFor(() => expect(faireEntrerDansLePipe).toHaveBeenCalled());
    const corps = faireEntrerDansLePipe.mock.calls[0][1];
    expect(corps).toEqual({ etape: "r1" });
    expect(corps).not.toHaveProperty("date_rdv");
  });
});
