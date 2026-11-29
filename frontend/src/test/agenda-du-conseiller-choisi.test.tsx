/**
 * L'assistante qui planifie POUR la conseillère voit l'agenda de la
 * conseillère.
 *
 * Constaté : la grille de la semaine était celle de l'assistante, vide,
 * alors que la conseillère avait six rendez-vous ; le créneau choisi était
 * déjà pris, et rien ne disait pour qui l'on réservait.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChoixDateRdv } from "@/components/crm/ChoixDateRdv";
import { RendezVousSection } from "@/components/crm/RendezVousSection";
import * as api from "@/lib/api";
import * as apiAgenda from "@/lib/api-agenda";
import type { Moi } from "@/lib/api";
import { cleMoi } from "@/hooks/useMoi";

const CAROLE = {
  id: "u-carole", email: "carole@test.local", nom: "WOOD", prenom: "Carole",
  role_global: null,
} as Moi;

function rendre(conseiller: { id: string | null; nom: string | null } | null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(cleMoi(), CAROLE);
  render(
    <QueryClientProvider client={client}>
      <ChoixDateRdv
        valeur="" onChangerDate={() => {}} heure="" onChangerHeure={() => {}}
        conseiller={conseiller}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Choisir une date/ }));
}

describe("ChoixDateRdv : l'agenda lu est celui du conseiller qui tiendra le rendez-vous", () => {
  let lire: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    vi.restoreAllMocks();
    lire = vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
      disponible: false, motif: "agenda_d_un_confrere", jours: [],
    });
  });

  it("planifier pour la conseillère lit SA grille et le dit", async () => {
    rendre({ id: "u-nicola", nom: "Nicola HORLICK" });
    await waitFor(() => expect(lire).toHaveBeenCalled());
    expect(lire.mock.calls[0][2]).toBe("u-nicola");
    expect(screen.getByText("Agenda de Nicola HORLICK")).toBeInTheDocument();
  });

  it.each([
    ["sa propre fiche", { id: "u-carole", nom: "Carole WOOD" }],
    ["une fiche sans conseiller", { id: null, nom: null }],
  ])("%s : sa propre grille, sans mention", async (_cas, conseiller) => {
    rendre(conseiller);
    await waitFor(() => expect(lire).toHaveBeenCalled());
    expect(lire.mock.calls[0]).toHaveLength(2);
    expect(screen.queryByText(/^Agenda de/)).toBeNull();
  });
});

/* L'agenda montré est celui du conseiller choisi, sur tous les écrans, pas
 * la grille de l'utilisateur. La fiche ne connaît que l'identifiant du
 * conseiller : le nom se lit au référentiel. « Reporter » suit la même
 * règle. */
describe("RendezVousSection : « Reporter » lit l'agenda du conseiller de la fiche", () => {
  let lire: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    vi.restoreAllMocks();
    lire = vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
      disponible: false, motif: "agenda_d_un_confrere", jours: [],
    });
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({
      elements: [{
        id: "r1", type: "strategie", date_prevue: "2099-01-05", heure_prevue: null,
        statut: "planifie", motif_non_honore: null, commentaire: null, titre: null,
        created_at: "2026-10-20T09:00:00Z",
      }],
    });
    vi.spyOn(api, "referentielConseillers").mockResolvedValue({
      elements: [{ id: "u-nicola", nom: "HORLICK", prenom: "Nicola", cabinet_ids: [] }],
    } as Awaited<ReturnType<typeof api.referentielConseillers>>);
  });

  it("la grille est celle de la conseillère, et le dit", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(cleMoi(), CAROLE);
    render(
      <QueryClientProvider client={client}>
        <RendezVousSection personneId="p1" conseillerId="u-nicola" />
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Reporter" }));
    fireEvent.click(screen.getByRole("button", { name: /Choisir une date/ }));

    await waitFor(() => expect(lire).toHaveBeenCalled());
    expect(lire.mock.calls[0][2]).toBe("u-nicola");
    expect(await screen.findByText("Agenda de Nicola HORLICK")).toBeInTheDocument();
  });
});
