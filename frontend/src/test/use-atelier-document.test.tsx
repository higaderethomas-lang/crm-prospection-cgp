/**
 * Le cycle Créer/Recomposer/Figer, extrait de `AtelierDER.tsx` et
 * `AtelierBilan.tsx`. Comportement inchangé : ces cas
 * couvraient déjà `avancer()`/`telechargerOfficiel()` dans les deux
 * suites d'atelier ; ici on verrouille le hook seul, une fois.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useAtelierDocument } from "@/hooks/useAtelierDocument";
import * as apiReglementaire from "@/lib/api-reglementaire";
import type { DocumentGenere } from "@/lib/api-reglementaire";

function document(sur: Partial<DocumentGenere> = {}): DocumentGenere {
  return {
    id: "doc-1", personne_id: "p1", type: "der",
    contenu_html: "", statut: "brouillon",
    genere_le: "2026-08-31T10:00:00Z", finalise_le: null, signe_le: null,
    date_limite_signature: null,
    signataires: [], nb_signes: 0, nb_signataires: 0, en_retard: false,
    ...sur,
  };
}

function rendre(type: apiReglementaire.TypeDocumentReglementaire = "der") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderHook(() => useAtelierDocument("p1", type), {
    wrapper: ({ children }) => (
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    ),
  });
}

describe("useAtelierDocument", () => {
  it("absent : avancer() crée le document du bon type", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    const creer = vi.spyOn(apiReglementaire, "creerDocumentGenere").mockResolvedValue(document());
    // `avancer()` enchaîne sur la finalisation du brouillon qu'il vient de
    // créer : ce test ne juge que l'appel de création, mais le second geste
    // part quand même.
    vi.spyOn(apiReglementaire, "finaliserDocumentGenere")
      .mockResolvedValue(document({ statut: "finalise" }));
    const { result } = rendre("bilan_patrimonial");
    await waitFor(() => expect(result.current.doc).toBeUndefined());
    await act(() => result.current.avancer());
    expect(creer).toHaveBeenCalledWith("p1", "bilan_patrimonial");
  });

  it("brouillon existant : avancer() recompose puis finalise, dans cet ordre", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [document({ id: "doc-9", statut: "brouillon" })],
    });
    const ordre: string[] = [];
    vi.spyOn(apiReglementaire, "recomposerDocumentGenere").mockImplementation(async (id) => {
      ordre.push("recomposer");
      return document({ id });
    });
    vi.spyOn(apiReglementaire, "finaliserDocumentGenere").mockImplementation(async (id) => {
      ordre.push("finaliser");
      return document({ id, statut: "finalise" });
    });
    const { result } = rendre();
    await waitFor(() => expect(result.current.doc?.id).toBe("doc-9"));
    await act(() => result.current.avancer());
    expect(ordre).toEqual(["recomposer", "finaliser"]);
  });

  it("un échec EXPOSE son motif et relâche enCours, sans casser l'atelier", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    vi.spyOn(apiReglementaire, "creerDocumentGenere").mockRejectedValue(new Error("panne"));
    const { result } = rendre();
    await waitFor(() => expect(result.current.doc).toBeUndefined());
    await act(() => result.current.avancer());
    /* LE HOOK EXPOSE, IL N'AFFICHE PAS. Il posait un `toast.error`, qui est
       muet ; un hook ne rend rien, et
       c'est l'atelier qui monte le message là où son bouton se trouve. */
    expect(result.current.refus).toBe("Le geste n'a pas abouti.");
    expect(result.current.enCours).toBe(false);
  });

  it("fige : vrai dès que le document existe et n'est plus en brouillon", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [document({ statut: "finalise" })],
    });
    const { result } = rendre();
    await waitFor(() => expect(result.current.fige).toBe(true));
  });

  it("telechargerOfficiel() ne fait rien sans document", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
    const telecharger = vi.spyOn(apiReglementaire, "telechargerPdfDocument").mockResolvedValue(undefined);
    const { result } = rendre();
    await waitFor(() => expect(result.current.doc).toBeUndefined());
    await act(() => result.current.telechargerOfficiel());
    expect(telecharger).not.toHaveBeenCalled();
  });

  it("telechargerOfficiel() télécharge le document qui existe", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [document({ id: "doc-7", statut: "finalise" })],
    });
    const telecharger = vi.spyOn(apiReglementaire, "telechargerPdfDocument").mockResolvedValue(undefined);
    const { result } = rendre();
    await waitFor(() => expect(result.current.doc?.id).toBe("doc-7"));
    await act(() => result.current.telechargerOfficiel());
    expect(telecharger).toHaveBeenCalledWith("doc-7");
  });

});
