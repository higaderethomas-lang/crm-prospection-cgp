/**
 * La checklist du référentiel de pièces (migration 0147) : le conseiller
 * choisit les pièces qu'il demande à son client, et chaque pièce choisie
 * porte une case cochée une fois que le client l'a déposée.
 *
 * Ce que ces tests tiennent : les pièces DEMANDÉES se lisent d'emblée et le
 * reste du référentiel se déplie d'un petit bouton, coché = demandé (l'état du CGP, pas du client), « Reçue »
 * suit `pieces_manquantes` du lien de dépôt - même source que le portail et
 * les relances - et un clic enregistre la liste ENTIÈRE aussitôt, sans
 * bouton Enregistrer séparé.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { PiecesDemandeesSelecteur } from "@/components/crm/PiecesDemandeesSelecteur";
import * as apiLienDepot from "@/lib/api-lien-depot";
import type { EtatLienDepot, PiecesDemandees } from "@/lib/api-lien-depot";

function rendre() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <PiecesDemandeesSelecteur personneId="p1" />
    </QueryClientProvider>,
  );
}

/** Déplie le reste du référentiel : seules les pièces DEMANDÉES se lisent
 *  d'emblée. */
async function deplierLesAutres() {
  fireEvent.click(await screen.findByRole("button", { name: /d'autres pièces/ }));
}

function referentiel(): PiecesDemandees["referentiel"] {
  return [
    { type: "piece_identite", libelle: "Pièce d'identité", requis: true },
    { type: "rib", libelle: "RIB", requis: true },
    { type: "kbis", libelle: "Extrait Kbis / RCS", requis: false },
  ];
}

function etatLien(surcharges: Partial<EtatLienDepot> = {}): EtatLienDepot {
  return {
    etat: "vivant",
    cree_le: "2026-08-14T09:00:00Z",
    expire_le: "2026-10-13T09:00:00Z",
    ouvert_le: null,
    revocable: true,
    chemin: "/depot/jeton-vivant",
    nb_pieces_recues: 0,
    derniere_piece_le: null,
    pieces_manquantes: [],
    ...surcharges,
  };
}

describe("la checklist du référentiel", () => {
  it("affiche tout le référentiel, coché sur ce qui est déjà demandé", async () => {
    vi.spyOn(apiLienDepot, "piecesDemandees").mockResolvedValue({
      personnalise: true, pieces: ["piece_identite"], referentiel: referentiel(),
    });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatLien());
    rendre();

    // La demandée est là tout de suite ; les autres attendent le dépli.
    expect(await screen.findByText("Pièce d'identité")).toBeInTheDocument();
    expect(screen.queryByText("RIB")).toBeNull();
    await deplierLesAutres();
    expect(screen.getByText("RIB")).toBeInTheDocument();
    expect(screen.getByText("Extrait Kbis / RCS")).toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: "Pièce d'identité" }),
    ).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "RIB" })).not.toBeChecked();
    // « Masquer les autres pièces », et non « Masquer d'autres pièces ».
    expect(
      screen.getByRole("button", { name: /^Masquer les autres pièces/ }),
    ).toBeInTheDocument();
  });

  it("une pièce demandée et arrivée se dit « Reçue » ; en attente sinon", async () => {
    vi.spyOn(apiLienDepot, "piecesDemandees").mockResolvedValue({
      personnalise: true, pieces: ["piece_identite", "rib"], referentiel: referentiel(),
    });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etatLien({ pieces_manquantes: [{ type: "rib", libelle: "RIB" }] }),
    );
    rendre();

    await screen.findByText("Pièce d'identité");
    const ligneIdentite = screen.getByText("Pièce d'identité").closest("li")!;
    expect(ligneIdentite).toHaveTextContent("Reçue");
    const ligneRib = screen.getByText("RIB").closest("li")!;
    expect(ligneRib).toHaveTextContent("En attente");
    expect(ligneRib).not.toHaveTextContent("Reçue");
  });

  it("une pièce non demandée ne porte aucun statut", async () => {
    vi.spyOn(apiLienDepot, "piecesDemandees").mockResolvedValue({
      personnalise: true, pieces: [], referentiel: referentiel(),
    });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatLien());
    rendre();

    await deplierLesAutres();
    const ligne = screen.getByText("Pièce d'identité").closest("li")!;
    expect(ligne).not.toHaveTextContent("Reçue");
    expect(ligne).not.toHaveTextContent("En attente");
  });

  it("cocher une pièce enregistre aussitôt la liste complète", async () => {
    vi.spyOn(apiLienDepot, "piecesDemandees").mockResolvedValue({
      personnalise: true, pieces: ["piece_identite"], referentiel: referentiel(),
    });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatLien());
    const definir = vi.spyOn(apiLienDepot, "definirPiecesDemandees").mockResolvedValue({
      personnalise: true, pieces: ["piece_identite", "rib"], referentiel: referentiel(),
    });
    rendre();

    // RIB n'est pas encore demandé : il vit dans le repli.
    await deplierLesAutres();
    fireEvent.click(screen.getByRole("checkbox", { name: "RIB" }));

    await waitFor(() =>
      expect(definir).toHaveBeenCalledWith("p1", ["piece_identite", "rib"]),
    );
  });

  it("décocher une pièce déjà demandée l'enlève de la liste envoyée", async () => {
    vi.spyOn(apiLienDepot, "piecesDemandees").mockResolvedValue({
      personnalise: true, pieces: ["piece_identite", "rib"], referentiel: referentiel(),
    });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatLien());
    const definir = vi.spyOn(apiLienDepot, "definirPiecesDemandees").mockResolvedValue({
      personnalise: true, pieces: ["piece_identite"], referentiel: referentiel(),
    });
    rendre();

    fireEvent.click(await screen.findByRole("checkbox", { name: "RIB" }));

    await waitFor(() => expect(definir).toHaveBeenCalledWith("p1", ["piece_identite"]));
  });

  it("un échec d'enregistrement se dit à l'écran, sans le faire planter", async () => {
    vi.spyOn(apiLienDepot, "piecesDemandees").mockResolvedValue({
      personnalise: false, pieces: [], referentiel: referentiel(),
    });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatLien());
    vi.spyOn(apiLienDepot, "definirPiecesDemandees").mockRejectedValue(new Error("réseau"));
    rendre();

    await deplierLesAutres();
    fireEvent.click(screen.getByRole("checkbox", { name: "Pièce d'identité" }));

    /* SUR LE SÉLECTEUR : un refus en toast passerait inaperçu, et la case
       reviendrait à sa valeur d'avant sans que rien n'explique pourquoi. */
    expect(await screen.findByRole("status")).toBeInTheDocument();
  });
});
