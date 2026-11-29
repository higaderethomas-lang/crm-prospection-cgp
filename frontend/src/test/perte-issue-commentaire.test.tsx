/**
 * Perte enrichie : la modale de perte
 * exige l'issue (Perte définitive / Report) et un commentaire libre non
 * vide en plus du motif ; le corps JSON envoyé au serveur les porte ; la
 * liste des perdus les affiche (BadgePerdu).
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/auth", () => ({ jetonAcces: async () => "jeton-de-test" }));

import { PerteModal } from "@/components/crm/PerteModal";
import { BadgePerdu } from "@/components/crm/BadgePerdu";
import { perdreProspect } from "@/lib/api";
import type { Prospect } from "@/lib/api-types";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function prospect(): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Martin", prenom: "Luc",
    telephone: "06 10 20 30 40", email: "l.martin@exemple.fr",
    conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: null, heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", profil: { objectifs: [] },
    photo_url: null, rdv_manque: false, derogation_conformite: false,
    statut_opportunite: "en_cours", date_relance: null,
    issue_perte: null, commentaire_perte: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  };
}

describe("PerteModal : issue et commentaire obligatoires", () => {
  it("bloque le bouton tant que motif, issue ou commentaire manquent", () => {
    render(
      <PerteModal prospect={prospect()} onClose={vi.fn()} onConfirm={vi.fn()} />,
    );
    const bouton = screen.getByRole("button", { name: /Marquer perdu/ });
    expect(bouton).toBeDisabled();

    fireEvent.click(screen.getByLabelText("Pas intéressé"));
    expect(bouton).toBeDisabled();

    fireEvent.click(screen.getByLabelText("Report"));
    expect(bouton).toBeDisabled();

    // Des espaces seuls ne font pas un commentaire.
    fireEvent.change(screen.getByLabelText("Commentaire"), {
      target: { value: "   " },
    });
    expect(bouton).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Commentaire"), {
      target: { value: "Projet reporté à la rentrée." },
    });
    expect(bouton).toBeEnabled();
  });

  it("confirme avec le motif, l'issue et le commentaire rogné", async () => {
    const onConfirm = vi.fn(async () => {});
    render(
      <PerteModal prospect={prospect()} onClose={vi.fn()} onConfirm={onConfirm} />,
    );
    fireEvent.click(screen.getByLabelText("Pas intéressé"));
    fireEvent.click(screen.getByLabelText("Perte définitive"));
    fireEvent.change(screen.getByLabelText("Commentaire"), {
      target: { value: "  Ne souhaite plus être contacté.  " },
    });
    fireEvent.click(screen.getByRole("button", { name: /Marquer perdu/ }));
    await waitFor(() =>
      expect(onConfirm).toHaveBeenCalledWith(
        "p1", "pas_interesse", "definitive", "Ne souhaite plus être contacté.",
      ),
    );
  });
});

describe("perdreProspect : transmission au réseau", () => {
  it("porte le motif, l'issue et le commentaire dans le corps JSON", async () => {
    const fetchMock = vi.fn(
      async (_url: string, _options: RequestInit) =>
        new Response(null, { status: 204 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await perdreProspect("p1", {
      motif: "autre",
      issue: "report",
      commentaire: "À revoir dans six mois.",
    });

    const [, options] = fetchMock.mock.calls[0];
    expect(JSON.parse(options.body as string)).toEqual({
      motif: "autre",
      issue: "report",
      commentaire: "À revoir dans six mois.",
    });
  });
});

describe("BadgePerdu : la perte se lit dans la liste", () => {
  it("affiche l'issue et le commentaire", () => {
    render(<BadgePerdu issue="report" commentaire="À revoir en janvier." />);
    expect(screen.getByText("Report")).toBeInTheDocument();
    expect(screen.getByText("À revoir en janvier.")).toBeInTheDocument();
  });

  it("« Perdu » seul sur une perte antérieure aux champs", () => {
    render(<BadgePerdu issue={null} commentaire={null} />);
    expect(screen.getByText("Perdu")).toBeInTheDocument();
  });
});
