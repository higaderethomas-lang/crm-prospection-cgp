/**
 * La date de signature d'une enveloppe est bornée des deux côtés : ni dans
 * le futur (`max`, jour local), ni avant la génération des documents
 * (`min`, servi par l'enveloppe). Le champ n'avait
 * qu'un `max`, et « 01/01/1999 » partait au serveur.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { EnveloppesEnCours } from "@/components/crm/EnveloppeEnCours";
import * as apiEnveloppes from "@/lib/api-enveloppes";
import { isoAujourdhui } from "@/lib/date-locale";

const ENVELOPPE: apiEnveloppes.Enveloppe = {
  id: "env-1",
  personne_id: "p1",
  nom: "Conformité client - Gisèle WEBER",
  statut: "envoyee",
  expire_le: "2026-11-30",
  envoyee_le: "2026-10-19T10:00:00Z",
  reference_signature_externe: null,
  documents: [
    { document_id: "d1", type: "der", libelle: "DER", ordre: 0,
      statut: "envoye_signature", signe_le: null, signataires: [] },
  ],
  signataires: [],
  en_retard: false,
  date_signature_min: "2026-10-12",
};

describe("Confirmer une enveloppe : la date de signature", () => {
  it("ne propose rien avant la génération ni après aujourd'hui", async () => {
    vi.spyOn(apiEnveloppes, "listerEnveloppes").mockResolvedValue({ elements: [ENVELOPPE] });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <EnveloppesEnCours personneId="p1" />
      </QueryClientProvider>,
    );
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));

    const champ = await screen.findByLabelText("Date de signature de l'enveloppe");
    expect(champ).toHaveAttribute("min", "2026-10-12");
    expect(champ).toHaveAttribute("max", isoAujourdhui());
  });
});
