/**
 * Autosave débouncée de DocumentReglementaireCard : le minuteur de 600 ms ne doit
 * jamais être perdu, ni à la
 * finalisation ni au démontage.
 *
 * L'éditeur Tiptap est remplacé par un textarea : sous jsdom, ProseMirror ne
 * traite pas les évènements de saisie synthétiques, on ne pourrait pas
 * déclencher `onChange` autrement. Ce fichier teste la carte, pas l'éditeur
 * (couvert par editeur-texte-riche.test.tsx).
 *
 * Le type d'exercice est `kyc`, un type resté gabarit : la lettre de
 * mission est composée, sa carte n'a pas d'éditeur.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/components/crm/EditeurTexteRiche", () => ({
  EditeurTexteRiche: ({
    contenu,
    onChange,
    lecture_seule,
  }: {
    contenu: string;
    onChange: (html: string) => void;
    lecture_seule?: boolean;
  }) => (
    <textarea
      aria-label="Contenu du document"
      defaultValue={contenu}
      readOnly={lecture_seule}
      onChange={(e) => onChange(e.target.value)}
    />
  ),
}));

import { DocumentReglementaireCard } from "@/components/crm/DocumentReglementaireCard";
import * as apiReglementaire from "@/lib/api-reglementaire";
import { SANS_SIGNATURE } from "./fixtures";

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

const BROUILLON: apiReglementaire.DocumentGenere = {
  id: "d1",
  personne_id: "p1",
  type: "kyc",
  contenu_html: "<p>Début.</p>",
  statut: "brouillon",
  genere_le: "2026-08-11T09:00:00Z",
  finalise_le: null,
  signe_le: null,
  ...SANS_SIGNATURE,
};

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("DocumentReglementaireCard - autosave débouncée", () => {
  it("finaliser vide le minuteur en attente : le PATCH part avant le POST", async () => {
    const appels: string[] = [];
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [BROUILLON],
    });
    const editer = vi
      .spyOn(apiReglementaire, "editerDocumentGenere")
      .mockImplementation(async () => {
        appels.push("patch");
        return BROUILLON;
      });
    const finaliser = vi
      .spyOn(apiReglementaire, "finaliserDocumentGenere")
      .mockImplementation(async () => {
        appels.push("finaliser");
        return { ...BROUILLON, statut: "finalise" as const };
      });

    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    const zone = await screen.findByLabelText("Contenu du document");

    // Frappe puis finalisation dans la foulée, en moins de 600 ms.
    fireEvent.change(zone, { target: { value: "<p>Dernière phrase.</p>" } });
    fireEvent.click(screen.getByRole("button", { name: /^Finaliser$/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /Confirmer/ }),
    );

    await waitFor(() => {
      expect(finaliser).toHaveBeenCalledTimes(1);
    });
    expect(editer).toHaveBeenCalledWith("d1", "<p>Dernière phrase.</p>");
    expect(appels).toEqual(["patch", "finaliser"]);
  });

  it("démontage pendant le débounce : le PATCH part quand même", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [BROUILLON],
    });
    const editer = vi
      .spyOn(apiReglementaire, "editerDocumentGenere")
      .mockResolvedValue(BROUILLON);

    const { unmount } = renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    const zone = await screen.findByLabelText("Contenu du document");
    fireEvent.change(zone, { target: { value: "<p>Saisie en cours.</p>" } });

    unmount();

    await waitFor(() => {
      expect(editer).toHaveBeenCalledWith("d1", "<p>Saisie en cours.</p>");
    });
  });

  /* Le flush qui échoue est le pire cas de la carte : le contenu figé et le
     PDF sont définitifs, aucune route ne repasse un document en brouillon. */
  it("flush en échec : pas de finalisation, la saisie reste rejouable", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [BROUILLON],
    });
    const editer = vi
      .spyOn(apiReglementaire, "editerDocumentGenere")
      .mockRejectedValueOnce(new Error("réseau coupé"))
      .mockResolvedValue(BROUILLON);
    const finaliser = vi
      .spyOn(apiReglementaire, "finaliserDocumentGenere")
      .mockResolvedValue({ ...BROUILLON, statut: "finalise" as const });

    const { unmount } = renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    const zone = await screen.findByLabelText("Contenu du document");

    fireEvent.change(zone, { target: { value: "<p>Dernière phrase.</p>" } });
    fireEvent.click(screen.getByRole("button", { name: /^Finaliser$/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /Confirmer/ }),
    );

    // Le bouton réactivé marque la fin de l'action : rien d'autre ne partira.
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Finaliser$/ })).toBeEnabled();
    });
    expect(editer).toHaveBeenCalledTimes(1);
    expect(finaliser).not.toHaveBeenCalled();

    // La saisie n'est pas perdue : le flush du démontage la rejoue.
    unmount();
    await waitFor(() => {
      expect(editer).toHaveBeenCalledTimes(2);
    });
    expect(editer).toHaveBeenLastCalledWith("d1", "<p>Dernière phrase.</p>");
  });

  it("contenu vide : Finaliser désactivé, actif dès la première frappe", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [{ ...BROUILLON, contenu_html: "<p></p>" }],
    });
    vi.spyOn(apiReglementaire, "editerDocumentGenere").mockResolvedValue(BROUILLON);

    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    const bouton = await screen.findByRole("button", { name: /^Finaliser$/ });
    expect(bouton).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Contenu du document"), {
      target: { value: "<p>Du contenu.</p>" },
    });
    expect(screen.getByRole("button", { name: /^Finaliser$/ })).toBeEnabled();
  });
});
