/**
 * Bouton « Exporter » de l'onglet Journal : le journal entier en CSV,
 * exportable en cas de contrôle.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  listerJournal: vi.fn(async () => ({
    elements: [{
      id: "e1", type: "interaction", date: "2026-11-10T09:30:00Z",
      libelle: "Rappelé.", auteur: "Wilfrid BOUVIER",
    }],
    total: 1, page: 1, par_page: 25,
  })),
  exporterJournal: vi.fn(),
}));
vi.mock("@/components/crm/RelanceProposeeEncart", () => ({
  RelanceProposeeEncart: () => null,
  RelanceApresRdvEncart: () => null,
}));

import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { JournalSection } from "@/components/crm/JournalSection";

function rendre() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <JournalSection personneId="p1" />
    </QueryClientProvider>,
  );
}

describe("JournalSection : export", () => {
  it("exporte le journal de la personne", async () => {
    vi.mocked(api.exporterJournal).mockResolvedValue(undefined);
    rendre();
    await screen.findByText("Rappelé.");
    fireEvent.click(screen.getByRole("button", { name: /exporter/i }));
    expect(api.exporterJournal).toHaveBeenCalledWith("p1");
  });

  it("écrit le refus sous le bouton", async () => {
    vi.mocked(api.exporterJournal).mockRejectedValue(
      new ApiError(500, "export_indisponible", "L'export n'a pas pu être téléchargé."),
    );
    rendre();
    await screen.findByText("Rappelé.");
    fireEvent.click(screen.getByRole("button", { name: /exporter/i }));
    await waitFor(() =>
      expect(screen.getByText("L'export n'a pas pu être téléchargé.")).toBeInTheDocument(),
    );
  });
});
