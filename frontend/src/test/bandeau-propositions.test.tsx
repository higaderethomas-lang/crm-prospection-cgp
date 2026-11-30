/**
 * Le bandeau de propositions des rendez-vous dans d'une section du bilan
 * n'affiche que les champs de la section et arbitre à un clic (Adopter un
 * conflit, Confirmer une proposition, Écarter).
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";

import { BandeauPropositions } from "@/components/crm/BandeauPropositions";
import * as api from "@/lib/api";
import type { PropositionTranscript } from "@/lib/api-types";
import { montantAffiche } from "@/test/fixtures";

function renderAvecQuery(ui: React.ReactElement, ecrit?: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (ecrit !== undefined) client.setQueryData(cleMoi(), {
      id: "u-conformite", email: "conformite@exemple.fr", nom: "BERTRAND", prenom: "Hélène",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  const rendu = render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return { client, ...rendu };
}

function proposition(surcharges: Partial<PropositionTranscript> = {}): PropositionTranscript {
  return {
    id: "prop1",
    champ: "impotRevenu",
    valeur: "12000",
    valeur_actuelle: null,
    citation: "environ douze mille d'impôt",
    certitude: "approximatif",
    statut: "a_confirmer",
    date_rdv: "2026-08-03",
    ...surcharges,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("BandeauPropositions", () => {
  it("filtre les propositions de sa section", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [
        proposition(),
        proposition({ id: "prop2", champ: "personne1.profession", valeur: "Architecte" }),
      ],
    });
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    expect(await screen.findByText("Impôt sur le revenu")).toBeInTheDocument();
    expect(screen.queryByText("Profession (personne 1)")).not.toBeInTheDocument();
  });

  it("aucune proposition pour la section : le bandeau ne se rend pas", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [proposition()],
    });
    const { container } = renderAvecQuery(
      <BandeauPropositions personneId="p1" section="objectifs" />,
    );

    await waitFor(() => expect(api.listerPropositionsTranscript).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("Confirmer envoie l'action confirmer puis invalide propositions et fiche", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [proposition()],
    });
    const agir = vi.spyOn(api, "agirSurPropositionTranscript").mockResolvedValue(undefined);
    const { client } = renderAvecQuery(
      <BandeauPropositions personneId="p1" section="fiscalite" />,
    );
    const spy = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(await screen.findByRole("button", { name: "Confirmer" }));

    await waitFor(() => expect(agir).toHaveBeenCalledWith("prop1", "confirmer"));
    const cles = spy.mock.calls.map(([f]) => JSON.stringify(f?.queryKey));
    expect(cles).toContain(JSON.stringify(["crm", "propositions-transcript", "p1"]));
    // Toutes les fiches : l'écran d'un foyer montre celle du porteur.
    expect(cles).toContain(JSON.stringify(["fiche-patrimoniale"]));
  });

  it("un conflit propose Adopter et montre la valeur actuelle", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [
        proposition({ statut: "conflit", valeur: "12000", valeur_actuelle: "9000", certitude: "affirme" }),
      ],
    });
    const agir = vi.spyOn(api, "agirSurPropositionTranscript").mockResolvedValue(undefined);
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    // Le montant se lit groupé, comme dans sa case ; le texte
    // rendu passe par la normalisation des blancs de Testing Library.
    expect(
      await screen.findByText(`au lieu de « ${montantAffiche("9000")} »`, {
        exact: false,
      }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Adopter" }));

    await waitFor(() => expect(agir).toHaveBeenCalledWith("prop1", "adopter"));
  });

  it("Écarter envoie l'action ecarter", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [proposition()],
    });
    const agir = vi.spyOn(api, "agirSurPropositionTranscript").mockResolvedValue(undefined);
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    fireEvent.click(await screen.findByRole("button", { name: "Écarter" }));

    await waitFor(() => expect(agir).toHaveBeenCalledWith("prop1", "ecarter"));
  });

  /* Les booléens servis en "true"/"false" se lisent Oui/Non, la date du
     RDV s'écrit en dateMoyenne (cohérence fiche), et les actions gèlent
     pendant le rechargement (le double-clic finirait en 409). */
  it("un booléen s'affiche Oui/Non, jamais true/false brut", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [
        proposition({
          champ: "ifi", valeur: "true", statut: "conflit", valeur_actuelle: "false",
        }),
      ],
    });
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    expect(await screen.findByText(/Oui/)).toBeInTheDocument();
    expect(screen.getByText(/au lieu de « Non »/)).toBeInTheDocument();
    expect(screen.queryByText(/true/)).not.toBeInTheDocument();
    expect(screen.queryByText(/false/)).not.toBeInTheDocument();
  });

  it("la date du RDV s'écrit en dateMoyenne, comme la fiche", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [proposition()],
    });
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    expect(await screen.findByText("RDV du 03/08/2026")).toBeInTheDocument();
  });

  it("citation nulle : pas d'italique ; certitude absente : rendu sûr, sans pastille", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [
        proposition({ citation: null, certitude: undefined as never }),
      ],
    });
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    expect(await screen.findByText("Impôt sur le revenu")).toBeInTheDocument();
    expect(screen.queryByText(/«/)).not.toBeInTheDocument();
    expect(screen.queryByText("Approximatif")).not.toBeInTheDocument();
  });

  it("les actions gèlent pendant le rechargement des propositions", async () => {
    vi.spyOn(api, "listerPropositionsTranscript")
      .mockResolvedValueOnce({ elements: [proposition()] })
      .mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "agirSurPropositionTranscript").mockResolvedValue(undefined);
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    fireEvent.click(await screen.findByRole("button", { name: "Confirmer" }));

    // L'action est passée, l'invalidation recharge : tant que le GET n'a
    // pas rendu, un second clic finirait en 409.
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Confirmer" })).toBeDisabled(),
    );
    expect(screen.getByRole("button", { name: "Écarter" })).toBeDisabled();
  });

  it("certitude non affirmée : pastille ambre ; citation en petit texte", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [
        proposition(),
        proposition({ id: "prop2", champ: "taxeFonciere", valeur: "1500", certitude: "affirme", citation: "" }),
      ],
    });
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />);

    expect(await screen.findByText("Approximatif")).toBeInTheDocument();
    expect(screen.getByText("« environ douze mille d'impôt »")).toBeInTheDocument();
    // La certitude « affirmé » ne porte pas de pastille.
    expect(screen.queryByText("Affirmé")).not.toBeInTheDocument();
  });
});

describe("le bandeau se lit pour le responsable conformité", () => {
  it("la proposition reste lisible, ses gestes sont éteints", async () => {
    vi.spyOn(api, "listerPropositionsTranscript").mockResolvedValue({
      elements: [proposition()],
    });
    renderAvecQuery(<BandeauPropositions personneId="p1" section="fiscalite" />, false);
    expect(await screen.findByText("Impôt sur le revenu")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirmer" })).toBeDisabled();
  });
});
