/**
 * La relance d'APRÈS-rendez-vous, proposée au CGP au même endroit que
 * celle de pièces. Le serveur propose et rend le
 * mail ; l'écran ne fait que le montrer et déclencher l'envoi d'un clic.
 *
 * Ces tests portent sur ce qui DIFFÈRE du jumeau : la phrase, la source, et
 * le fait que l'aperçu est en lecture seule. Le reste de la présentation est
 * couvert par `relance-proposee-encart.test.tsx`, les deux passant par le
 * même composant.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { RelanceApresRdvEncart } from "@/components/crm/RelanceProposeeEncart";
import * as apiDepot from "@/lib/api-lien-depot";
import type { EtatRelanceApresRdv } from "@/lib/api-lien-depot";

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const rendu = render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return { client, ...rendu };
}

function etat(surcharges: Partial<EtatRelanceApresRdv> = {}): EtatRelanceApresRdv {
  return {
    proposee: true,
    jours: 4,
    rendez_vous_id: "rdv-1",
    rendez_vous_le: "2026-09-03",
    destinataire: "b.garnier@exemple.fr",
    sujet: "Bastien GARNIER et Marcel LEROY - Suite à notre rendez-vous",
    corps: "Bonjour Bastien,\n\nJe reviens vers vous à la suite...",
    ...surcharges,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("RelanceApresRdvEncart", () => {
  it("annonce le rendez-vous resté sans suite", async () => {
    vi.spyOn(apiDepot, "etatRelanceApresRdv").mockResolvedValue(etat());
    renderAvecQuery(<RelanceApresRdvEncart personneId="p1" />);

    expect(
      await screen.findByText(
        "Rendez-vous tenu il y a 4 jours, sans suite : relancer ?",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("À : b.garnier@exemple.fr")).toBeInTheDocument();
  });

  it("rien à relancer : l'encart ne se rend pas", async () => {
    vi.spyOn(apiDepot, "etatRelanceApresRdv").mockResolvedValue(
      etat({
        proposee: false, jours: null, rendez_vous_id: null,
        rendez_vous_le: null, destinataire: null, sujet: null, corps: null,
      }),
    );
    const { container } = renderAvecQuery(
      <RelanceApresRdvEncart personneId="p1" />,
    );

    await waitFor(() => expect(apiDepot.etatRelanceApresRdv).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("l'aperçu montre le mail du serveur, EN LECTURE SEULE", async () => {
    /* Le corps n'est jamais renvoyé au serveur : un champ éditable
       promettrait une personnalisation qui ne partirait pas. */
    vi.spyOn(apiDepot, "etatRelanceApresRdv").mockResolvedValue(etat());
    renderAvecQuery(<RelanceApresRdvEncart personneId="p1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));

    const sujet = await screen.findByLabelText("Sujet");
    expect(sujet).toHaveValue(
      "Bastien GARNIER et Marcel LEROY - Suite à notre rendez-vous",
    );
    expect(sujet).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Message")).toHaveAttribute("readonly");
  });

  it("le clic envoie et n'appelle QUE sa propre route", async () => {
    /* Les deux encarts vivent au même endroit : une erreur de câblage
       enverrait la relance de pièces à la place de celle-ci. */
    vi.spyOn(apiDepot, "etatRelanceApresRdv").mockResolvedValue(etat());
    const envoiApresRdv = vi
      .spyOn(apiDepot, "envoyerRelanceApresRdv")
      .mockResolvedValue({
        id: "m1",
        destinataire: "b.garnier@exemple.fr",
        envoyer_le: "2026-09-07T17:00:00Z",
      });
    const envoiPieces = vi.spyOn(apiDepot, "envoyerRelanceProposee");
    renderAvecQuery(<RelanceApresRdvEncart personneId="p1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Envoyer la relance" }),
    );

    await waitFor(() => expect(envoiApresRdv).toHaveBeenCalledWith("p1"));
    expect(envoiPieces).not.toHaveBeenCalled();
  });

  it("un refus se lit à l'endroit du geste, sans toast", async () => {
    /* Règle de l'application : plus aucun toast, le compte rendu s'affiche
       dans l'encart. */
    vi.spyOn(apiDepot, "etatRelanceApresRdv").mockResolvedValue(etat());
    vi.spyOn(apiDepot, "envoyerRelanceApresRdv").mockRejectedValue(
      new Error("409"),
    );
    renderAvecQuery(<RelanceApresRdvEncart personneId="p1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Envoyer la relance" }),
    );

    expect(
      await screen.findByText(/L'envoi de la relance a échoué/),
    ).toBeInTheDocument();
  });
});
