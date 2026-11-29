/**
 * Le client retire une pièce déposée par erreur, et le portail lui signale
 * une pièce reconnue hors de ce qui lui est demandé. Module d'API mocké :
 * api-depot-public.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import DepotPieces from "@/pages/DepotPieces";
import * as apiDepot from "@/lib/api-depot-public";
import { ErreurDepotApi, type PieceRecueDepot, type VueDepot } from "@/lib/api-depot-public";

function vue(recues: PieceRecueDepot[]): VueDepot {
  return {
    prenom: "Camille",
    pieces_attendues: [],
    pieces_recues: recues,
    formulaire: { coordonnees_soumises_le: null },
  };
}

const KBIS: PieceRecueDepot = {
  id: "piece-1",
  nom_fichier: "kbis.pdf",
  libelle_affiche: "Extrait Kbis / RCS",
  type_piece: "kbis",
  deposee_le: "2026-11-12T10:00:00Z",
  verdicts: [],
  hors_demande: "Extrait Kbis / RCS",
};

const RIB: PieceRecueDepot = {
  id: "piece-2",
  nom_fichier: "rib.pdf",
  libelle_affiche: "RIB",
  type_piece: "rib",
  deposee_le: "2026-11-12T10:00:00Z",
  verdicts: [],
  hors_demande: null,
};

function rendre() {
  return render(
    <MemoryRouter initialEntries={["/depot/jeton-x"]}>
      <Routes>
        <Route path="/depot/:jeton" element={<DepotPieces />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(apiDepot, "lireDriveDepot").mockResolvedValue({ elements: [] });
  try {
    window.localStorage.clear();
  } catch {
    /* stockage indisponible : sans effet sur ces tests */
  }
});

describe("retirer une pièce déposée", () => {
  it("demande confirmation, puis retire la pièce et relit la page", async () => {
    const lire = vi.spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vue([RIB]))
      .mockResolvedValueOnce(vue([]));
    const retirer = vi.spyOn(apiDepot, "retirerPieceDepot").mockResolvedValue();
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer RIB" }));
    expect(await screen.findByText("Supprimer cette pièce ?")).toBeInTheDocument();
    expect(screen.getByText("Votre conseiller ne la recevra pas.")).toBeInTheDocument();
    expect(retirer).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(retirer).toHaveBeenCalledWith("jeton-x", "piece-2"));
    await waitFor(() => expect(screen.queryByText("rib.pdf")).not.toBeInTheDocument());
    expect(lire).toHaveBeenCalledTimes(2);
  });

  it("annuler ne retire rien", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vue([RIB]));
    const retirer = vi.spyOn(apiDepot, "retirerPieceDepot").mockResolvedValue();
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer RIB" }));
    fireEvent.click(await screen.findByRole("button", { name: "Annuler" }));

    await waitFor(() =>
      expect(screen.queryByText(/Votre conseiller ne la recevra pas/)).not.toBeInTheDocument());
    expect(retirer).not.toHaveBeenCalled();
    expect(screen.getByText("RIB")).toBeInTheDocument();
  });

  it("le refus du serveur se lit dans la fenêtre", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vue([RIB]));
    vi.spyOn(apiDepot, "retirerPieceDepot").mockRejectedValue(
      new ErreurDepotApi(
        409,
        "piece_deja_traitee",
        "Votre conseiller a déjà traité ce document : contactez-le pour le retirer.",
      ),
    );
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer RIB" }));
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));

    expect(
      await screen.findByText(
        "Votre conseiller a déjà traité ce document : contactez-le pour le retirer.",
      ),
    ).toBeInTheDocument();
  });
});

describe("retrait d'une pièce déjà partie", () => {
  it("un 404 relit la page au lieu de laisser une vue périmée", async () => {
    const lire = vi.spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vue([RIB]))
      .mockResolvedValueOnce(vue([]));
    vi.spyOn(apiDepot, "retirerPieceDepot").mockRejectedValue(
      new ErreurDepotApi(404, "piece_introuvable", "Ce document n'est plus disponible. Rechargez la page."),
    );
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer RIB" }));
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(lire).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByText("rib.pdf")).not.toBeInTheDocument());
  });
});

describe("pièce reconnue hors demande", () => {
  it("demande au client si c'est une erreur, avec ses deux gestes", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vue([KBIS, RIB]));
    rendre();

    expect(
      await screen.findByText(
        "Ce document semble être « Extrait Kbis / RCS », qui ne fait pas partie "
        + "des pièces demandées. Est-ce une erreur ?",
      ),
    ).toBeInTheDocument();
    // Une seule question : le RIB est demandé.
    expect(screen.getAllByText(/Est-ce une erreur/)).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Le garder" })).toBeInTheDocument();
  });

  it("« Supprimer » ouvre la même confirmation que le retrait", async () => {
    vi.spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vue([KBIS]))
      .mockResolvedValueOnce(vue([]));
    const retirer = vi.spyOn(apiDepot, "retirerPieceDepot").mockResolvedValue();
    rendre();

    await screen.findByText(/Est-ce une erreur/);
    fireEvent.click(
      screen.getByRole("button", { name: "Supprimer ce document : Extrait Kbis / RCS" }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(retirer).toHaveBeenCalledWith("jeton-x", "piece-1"));
  });

  it("« Le garder » retire la question, la pièce reste", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vue([KBIS]));
    const retirer = vi.spyOn(apiDepot, "retirerPieceDepot").mockResolvedValue();
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Le garder" }));

    expect(screen.queryByText(/Est-ce une erreur/)).not.toBeInTheDocument();
    expect(screen.getByText("kbis.pdf")).toBeInTheDocument();
    expect(retirer).not.toHaveBeenCalled();
  });

  it("une pièce sans type reconnu ne porte aucune question", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vue([RIB]));
    rendre();

    await screen.findByText("RIB");
    expect(screen.queryByText(/Est-ce une erreur/)).not.toBeInTheDocument();
  });
});
