/**
 * Le gel se lit sur la fiche.
 *
 * La fiche ouverte depuis la tuile « Gels à lever » ne dit pas seulement
 * « LCB-FT client · Contrôler » : elle dit le gel.
 * La levée ne ferme pas la fenêtre sans compte rendu (le contrôle cesse
 * d'être dû, la ligne se démonterait avec sa fenêtre), et la décision
 * reste lisible sur la fiche.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ControleLcbft } from "@/components/crm/ControleLcbft";
import * as api from "@/lib/api-lcbft";
import type { CorrespondanceCriblage, EtatLcbft } from "@/lib/api-lcbft";

const DEFINITION = {
  questions: [
    { cle: "gel_avoirs", question: "Criblage du registre des gels", type: "single", obligatoire: true,
      options: [
        { code: "aucune_correspondance", libelle: "Aucune correspondance" },
        { code: "correspondance_a_lever", libelle: "Correspondance à lever" },
      ] },
  ],
};

const A_LEVER: CorrespondanceCriblage = {
  id: "corr1", nom_registre: "ZWEIG", source: "nom", nature: "Personne physique",
  date_naissance_registre: null, motifs_registre: "", fondements: [],
  statut: "a_lever", motif: null, statue_le: null, statue_par_nom: null,
};
const LEVEE: CorrespondanceCriblage = {
  ...A_LEVER, statut: "levee", motif: "Homonyme, date de naissance différente",
  statue_le: "2026-10-20T09:00:00Z", statue_par_nom: "Raoul DUMONT",
};

function etat(surcharge: Partial<EtatLcbft>): EtatLcbft {
  return {
    client: null, historique: [], requis: false, motifs: [], prefill: {},
    correspondances: [], ...surcharge,
  };
}

function rendre() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ControleLcbft personneId="p1" modele="lcbft_client" variante="ligne" />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "lireDefinitionLcbft").mockResolvedValue(DEFINITION);
});

describe("La section LCB-FT client dit le gel", () => {
  it("une correspondance ouverte pose « Gel à lever » en tête de la ligne", async () => {
    vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(
      etat({ requis: true, correspondances: [A_LEVER] }),
    );
    rendre();
    expect(await screen.findByText("Gel à lever")).toBeInTheDocument();
  });

  it("sans correspondance, aucun badge de gel", async () => {
    vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(etat({ requis: true }));
    rendre();
    expect(await screen.findByText("LCB-FT client")).toBeInTheDocument();
    expect(screen.queryByText("Gel à lever")).not.toBeInTheDocument();
  });
});

describe("La levée de doute reste lisible sur la fiche", () => {
  it("la décision se lit même quand le contrôle n'est plus dû", async () => {
    vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(etat({ correspondances: [LEVEE] }));
    rendre();
    expect(
      await screen.findByText(
        "Gel levé le 20/10/2026 par Raoul DUMONT : Homonyme, date de naissance différente.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Gel à lever")).not.toBeInTheDocument();
  });

  it("une correspondance retenue se dit retenue", async () => {
    vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(etat({
      correspondances: [{ ...LEVEE, statut: "retenue", motif: "Même date de naissance" }],
    }));
    rendre();
    expect(
      await screen.findByText("Gel retenu le 20/10/2026 par Raoul DUMONT : Même date de naissance."),
    ).toBeInTheDocument();
  });

  it("lever laisse la fenêtre ouverte et rend compte à l'endroit du geste", async () => {
    /* Avant la levée : dû, à cause du gel. Après : plus dû, la décision
       portée par l'état. C'est ce basculement qui démontait la fenêtre. */
    vi.spyOn(api, "lireEtatLcbft")
      .mockResolvedValueOnce(etat({ requis: true, correspondances: [A_LEVER] }))
      .mockResolvedValue(etat({ correspondances: [LEVEE] }));
    vi.spyOn(api, "lireCriblage")
      .mockResolvedValueOnce({
        etat: "correspondance_a_lever", registre_disponible: true,
        publication_le: "2026-10-20", correspondances: [A_LEVER],
      })
      .mockResolvedValue({
        etat: "aucune_correspondance", registre_disponible: true,
        publication_le: "2026-10-20", correspondances: [LEVEE],
      });
    vi.spyOn(api, "statuerCorrespondance").mockResolvedValue(LEVEE);
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Lever" }));
    fireEvent.change(await screen.findByLabelText("Motif de la décision"), {
      target: { value: "Homonyme, date de naissance différente" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Lever" }).at(-1) as HTMLButtonElement);

    expect(await screen.findByRole("status")).toHaveTextContent("Gel levé.");
    await waitFor(() => expect(api.lireEtatLcbft).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});
