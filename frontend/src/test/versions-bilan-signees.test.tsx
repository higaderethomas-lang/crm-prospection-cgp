/**
 * Chaque bilan envoyé en signature est conservé,
 * daté et consultable dans la fiche. Il sert de photo de départ au R1 et de
 * point de comparaison à la revue annuelle.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { VersionsBilanSignees, versionsDuBilan } from "@/components/crm/VersionsBilanSignees";
import * as api from "@/lib/api-reglementaire";
import type { DocumentGenere } from "@/lib/api-reglementaire";

function doc(surcharges: Partial<DocumentGenere>): DocumentGenere {
  return {
    id: "d", personne_id: "p1", affaire_id: null, type: "bilan_patrimonial",
    contenu_html: null, statut: "signe", genere_le: "2026-01-10T09:00:00Z",
    finalise_le: "2026-01-12T09:00:00Z", signe_le: "2026-01-15",
    proposition_id: null, date_limite_signature: null, signataires: [],
    nb_signes: 1, nb_signataires: 1, en_retard: false,
    ...surcharges,
  } as DocumentGenere;
}

const DOCS = [
  doc({ id: "brouillon", statut: "brouillon", signe_le: null, finalise_le: null, genere_le: "2026-11-01T09:00:00Z" }),
  doc({ id: "der", type: "der" }),
  doc({ id: "v2", statut: "envoye_signature", signe_le: null, finalise_le: "2026-10-02T09:00:00Z" }),
  doc({ id: "v1", statut: "signe", signe_le: "2026-01-15" }),
  doc({ id: "refus", statut: "refuse", signe_le: null, finalise_le: "2026-05-02T09:00:00Z" }),
];

beforeEach(() => vi.restoreAllMocks());

describe("versionsDuBilan", () => {
  it("garde les bilans partis en signature, du plus récent au plus ancien", () => {
    expect(versionsDuBilan(DOCS).map((d) => d.id)).toEqual(["v2", "refus", "v1"]);
  });

  it("écarte le brouillon et les autres types de documents", () => {
    const ids = versionsDuBilan(DOCS).map((d) => d.id);
    expect(ids).not.toContain("brouillon");
    expect(ids).not.toContain("der");
  });
});

describe("VersionsBilanSignees", () => {
  function rendre() {
    vi.spyOn(api, "listerDocumentsGeneres").mockResolvedValue({ elements: DOCS });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}><VersionsBilanSignees personneId="p1" /></QueryClientProvider>,
    );
  }

  it("liste chaque version avec sa date et son état", async () => {
    rendre();
    const lignes = await screen.findAllByTestId("version-bilan");
    expect(lignes).toHaveLength(3);
    expect(lignes[0]).toHaveTextContent(/En attente de signature/);
    expect(lignes[2]).toHaveTextContent(/Signé le/);
    expect(lignes[2]).toHaveTextContent(/2026/);
  });

  it("ouvre le PDF de la version choisie", async () => {
    const ouvrir = vi.spyOn(api, "ouvrirPdfDocument").mockResolvedValue(undefined);
    rendre();
    const lignes = await screen.findAllByTestId("version-bilan");
    fireEvent.click(lignes[2].querySelector("button[aria-label^='Ouvrir']")!);
    expect(ouvrir).toHaveBeenCalledWith("v1", expect.any(String));
  });

  /* Sans version, pas de carte ; la ligne du bilan,
     dans la carte Documents, dit déjà qu'il n'est pas parti. */
  it("aucune version : pas de carte", async () => {
    const lecture = vi.spyOn(api, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(<QueryClientProvider client={client}><VersionsBilanSignees personneId="p1" /></QueryClientProvider>);
    await waitFor(() => expect(lecture).toHaveBeenCalled());
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(container).toBeEmptyDOMElement();
  });

  it("une version signée puis remplacée le dit, et la carte a le dessin des lignes", async () => {
    vi.spyOn(api, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        doc({ id: "v3", statut: "signe", signe_le: "2026-11-27" }),
        doc({ id: "v1", statut: "signe", signe_le: "2025-03-14" }),
      ],
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><VersionsBilanSignees personneId="p1" /></QueryClientProvider>);
    const lignes = await screen.findAllByTestId("version-bilan");
    expect(lignes[1]).toHaveTextContent("Signé le 14/03/2025 · remplacée le 27/11/2026");
    expect(lignes[0]).not.toHaveTextContent("remplacée");
    expect(screen.getByRole("button", { name: "Télécharger Bilan du 27/11/2026" })).toBeInTheDocument();
  });
});
