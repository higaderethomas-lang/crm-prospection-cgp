/**
 * Le choix du bilan du foyer, et le bilan conservé.
 *
 * Quand les deux personnes ont déjà un
 * bilan rempli, l'écran DEMANDE lequel devient celui du foyer. L'autre est
 * conservé et reste consultable, jamais supprimé.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { FoyerSituationFamiliale } from "@/components/crm/FoyerSituationFamiliale";
import {
  BilanConserveCard, resumeBilanConserve,
} from "@/components/crm/BilanConserveCard";
import * as apiBase from "@/lib/api-base-client";
import * as api from "@/lib/api";
import { confirmerSuppression } from "./aide-confirmation";

const MOI = "p1";
const CONJOINT = "p2";

function rendre(composant: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={qc}>{composant}</QueryClientProvider>
    </MemoryRouter>,
  );
}

const FOYER_A_TRANCHER = {
  foyer_id: "f1",
  membres: [
    {
      id: CONJOINT, prenom: "Gisèle", nom: "WEBER",
      statut: "client", bilan_rempli: true,
    },
  ],
  bilan_personne_id: null,
  choix_bilan_requis: true,
  bilan_rempli: true,
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "rechercherCrm").mockResolvedValue({ elements: [] } as never);
});

describe("le choix du bilan du foyer", () => {
  it("demande lequel fait foi quand les deux bilans sont remplis", async () => {
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue(FOYER_A_TRANCHER);
    const choisir = vi
      .spyOn(apiBase, "choisirBilanFoyer")
      .mockResolvedValue(FOYER_A_TRANCHER);
    rendre(<FoyerSituationFamiliale personneId={MOI} />);

    expect(
      await screen.findByText(/lequel garder/),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: /Celui de Gisèle WEBER/ }),
    );
    await waitFor(() => expect(choisir).toHaveBeenCalledWith(MOI, CONJOINT));
  });

  it("ne demande rien quand un seul bilan est rempli, et nomme le porteur", async () => {
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      ...FOYER_A_TRANCHER,
      bilan_personne_id: CONJOINT,
      choix_bilan_requis: false,
      bilan_rempli: false,
    });
    rendre(<FoyerSituationFamiliale personneId={MOI} />);

    expect(await screen.findByText("Gisèle WEBER")).toBeInTheDocument();
    expect(screen.queryByText(/lequel garder/)).toBeNull();
    expect(
      /* « portés » au pluriel : la phrase énumère le
         bilan ET les coordonnées, devenues communes au foyer. */
      screen.getByText(/portés par Gisèle WEBER/),
    ).toBeInTheDocument();
  });

  it("prévient avant de détacher la fiche qui porte le bilan du foyer", async () => {
    /** Le bilan ne suit pas la personne, il reste où il a été écrit : le
     *  copier compterait deux fois le même patrimoine. On le dit avant. */
    vi.spyOn(apiBase, "etatFoyer").mockResolvedValue({
      ...FOYER_A_TRANCHER,
      bilan_personne_id: MOI,
      choix_bilan_requis: false,
    });
    const detacher = vi.spyOn(apiBase, "detacherFoyer").mockResolvedValue();
    rendre(<FoyerSituationFamiliale personneId={MOI} />);

    fireEvent.click(await screen.findByLabelText("Retirer Gisèle WEBER du foyer"));

    // L'avertissement s'écrit dans la fenêtre des actifs ; « Annuler » ne détache rien.
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Retirer Gisèle WEBER du foyer ?");
    confirmerSuppression("Annuler");
    expect(detacher).not.toHaveBeenCalled();
  });
});

describe("le bilan conservé", () => {
  it("ne retient que les totaux non nuls", () => {
    expect(
      resumeBilanConserve({
        biensImmobiliers: [{ valeur: "300 000", creditRestant: "100000" }],
        placementsFinanciers: [{ encours: "40000" }],
        liquidites: "10000",
        valorisationSociete: "",
        impotRevenu: "9000",
      }),
    ).toEqual([
      { libelle: "Patrimoine immobilier", montant: 300000 },
      { libelle: "Patrimoine financier", montant: 50000 },
      { libelle: "Crédits en cours", montant: 100000 },
      { libelle: "Charges annuelles", montant: 9000 },
    ]);
    expect(resumeBilanConserve({})).toEqual([]);
  });

  it("se lit par le chemin `propre`, celui qui ne compose rien", async () => {
    const lire = vi.spyOn(api, "lireFichePatrimoniale").mockResolvedValue({
      donnees: { liquidites: "12000" },
      personne: { nom: "Weber", prenom: "Pierre" },
      updated_at: "2026-08-18T10:00:00Z",
    } as never);
    rendre(<BilanConserveCard personneId={MOI} />);

    fireEvent.click(
      await screen.findByRole("button", { name: /Ouvrir le bilan conservé/ }),
    );

    expect(await screen.findByText("Bilan conservé")).toBeInTheDocument();
    expect(lire).toHaveBeenCalledWith(MOI, { propre: true });
    expect(await screen.findByText(/^12\s\d{3}\s€$/)).toBeInTheDocument();
  });
});
