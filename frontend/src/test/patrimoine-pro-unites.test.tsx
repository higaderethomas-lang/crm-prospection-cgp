/**
 * Patrimoine professionnel ne doit pas écrire l'unité deux fois, comme
 * « Chiffre d'affaires (dernier exercice clos, €) » au libellé et « € » dans
 * la case ; de même pour « Valorisation estimée (€) » et le volet holding
 * (« € N-1 »). L'unité vit dans la case seulement, même règle qu'en
 * Fiscalité.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AuditSociete } from "@/components/crm/AuditSociete";
import type { SocietePro } from "@/pages/FicheClient";

const HOLDING = {
  id: "l1", nom: "Bellerive Gestion", forme: "SAS", valorisation: "1000000",
  parts: "100", attribution: "personne1", role: "dirigeant", nature: "holding",
} as unknown as SocietePro;

describe("Patrimoine professionnel : l'unité dans la case, jamais au libellé", () => {
  it("aucun libellé ne porte « € », les montants le portent dans leur case", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuditSociete societe={HOLDING} onChange={() => {}} />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Détails/ }));
    const libelles = Array.from(document.querySelectorAll("label")).map((l) => l.textContent ?? "");
    expect(libelles).toContain("Chiffre d'affaires (dernier exercice clos)");
    expect(libelles).toContain("Valorisation estimée");
    expect(libelles).toContain("Revenus de dividendes (N-1)");
    expect(libelles.filter((l) => l.includes("€"))).toEqual([]);
    const valorisation = screen.getByLabelText("Valorisation de Bellerive Gestion");
    expect(valorisation.parentElement?.textContent).toBe("€");
  });
});
