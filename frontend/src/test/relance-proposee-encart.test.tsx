/**
 * La relance de pièces proposée au CGP, en tête du
 * journal. Le serveur propose et rend le mail ; l'écran ne fait que le
 * montrer et déclencher l'envoi d'un clic.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { RelanceProposeeEncart } from "@/components/crm/RelanceProposeeEncart";
import * as apiDepot from "@/lib/api-lien-depot";
import type { EtatRelanceProposee } from "@/lib/api-lien-depot";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";

function renderAvecQuery(ui: React.ReactElement, ecrit?: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (ecrit !== undefined) {
    client.setQueryData(cleMoi(), {
      id: "u-raoul", email: "raoul@test.local", nom: "DUMONT", prenom: "Raoul",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  }
  const rendu = render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return { client, ...rendu };
}

function etat(surcharges: Partial<EtatRelanceProposee> = {}): EtatRelanceProposee {
  return {
    proposee: true,
    jours: 3,
    lien_cree_le: "2026-08-14T10:00:00Z",
    destinataire: "b.garnier@exemple.fr",
    sujet: "Les pièces de votre dossier",
    corps: "Bonjour Bastien,\n\nPour compléter votre dossier...",
    ...surcharges,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("RelanceProposeeEncart", () => {
  it("annonce le silence du client quand la relance est proposée", async () => {
    vi.spyOn(apiDepot, "etatRelanceProposee").mockResolvedValue(etat());
    renderAvecQuery(<RelanceProposeeEncart personneId="p1" />);

    expect(
      await screen.findByText("Aucune pièce déposée depuis 3 jours : relancer ?"),
    ).toBeInTheDocument();
    expect(screen.getByText("À : b.garnier@exemple.fr")).toBeInTheDocument();
    /* Le mail part chez le client, il ne part plus
       d'un clic dans l'encart sans avoir été lu. L'envoi vit dans l'aperçu. */
    expect(
      screen.queryByRole("button", { name: "Envoyer la relance" }),
    ).toBeNull();
    expect(screen.getByRole("button", { name: "Ouvrir le mail" })).toBeInTheDocument();
  });

  it("rien à relancer : l'encart ne se rend pas", async () => {
    vi.spyOn(apiDepot, "etatRelanceProposee").mockResolvedValue(
      etat({
        proposee: false, jours: null, lien_cree_le: null,
        destinataire: null, sujet: null, corps: null,
      }),
    );
    const { container } = renderAvecQuery(<RelanceProposeeEncart personneId="p1" />);

    await waitFor(() => expect(apiDepot.etatRelanceProposee).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  /* L'aperçu est en lecture seule : le corps n'est jamais renvoyé au
     serveur, un champ éditable promettrait une personnalisation qui ne
     partirait pas. */
  it("l'aperçu montre l'objet et le corps, non modifiables", async () => {
    vi.spyOn(apiDepot, "etatRelanceProposee").mockResolvedValue(etat());
    renderAvecQuery(<RelanceProposeeEncart personneId="p1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));

    const sujet = await screen.findByLabelText("Sujet");
    expect(sujet).toHaveValue("Les pièces de votre dossier");
    expect(sujet).toHaveAttribute("readonly");
    const corps = screen.getByLabelText("Message");
    expect(corps).toHaveValue(
      "Bonjour Bastien,\n\nPour compléter votre dossier...",
    );
    expect(corps).toHaveAttribute("readonly");
  });

  it("Envoyer la relance appelle l'API et invalide le journal", async () => {
    vi.spyOn(apiDepot, "etatRelanceProposee").mockResolvedValue(etat());
    const envoi = vi.spyOn(apiDepot, "envoyerRelanceProposee").mockResolvedValue({
      id: "mail1",
      destinataire: "b.garnier@exemple.fr",
      envoyer_le: "2026-08-17T12:30:00Z",
    });
    const { client } = renderAvecQuery(<RelanceProposeeEncart personneId="p1" />);
    const spy = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Envoyer la relance" }),
    );

    await waitFor(() => expect(envoi).toHaveBeenCalledWith("p1"));
    const cles = spy.mock.calls.map(([f]) => JSON.stringify(f?.queryKey));
    expect(cles).toContain(JSON.stringify(["crm", "relance-proposee", "p1"]));
    // Le mail envoyé devient une ligne du journal : il suit.
    expect(cles).toContain(JSON.stringify(["crm", "journal", "p1"]));
  });

  it("un refus d'envoi ne se relit pas à la réouverture de l'aperçu", async () => {
    vi.spyOn(apiDepot, "etatRelanceProposee").mockResolvedValue(etat());
    vi.spyOn(apiDepot, "envoyerRelanceProposee").mockRejectedValue(new Error("panne"));
    renderAvecQuery(<RelanceProposeeEncart personneId="p1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));
    fireEvent.click(await screen.findByRole("button", { name: "Envoyer la relance" }));
    expect(await screen.findByText(/échoué|panne/)).toBeInTheDocument();

    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    await waitFor(() => expect(screen.queryByLabelText("Sujet")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le mail" }));

    await screen.findByLabelText("Sujet");
    expect(screen.queryByText(/échoué|panne/)).toBeNull();
  });

  it("après l'envoi, l'encart disparaît", async () => {
    vi.spyOn(apiDepot, "etatRelanceProposee")
      .mockResolvedValueOnce(etat())
      .mockResolvedValue(
        etat({
          proposee: false, jours: null, lien_cree_le: null,
          destinataire: null, sujet: null, corps: null,
        }),
      );
    vi.spyOn(apiDepot, "envoyerRelanceProposee").mockResolvedValue({
      id: "mail1",
      destinataire: "b.garnier@exemple.fr",
      envoyer_le: "2026-08-17T12:30:00Z",
    });
    renderAvecQuery(<RelanceProposeeEncart personneId="p1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir le mail" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Envoyer la relance" }),
    );

    await waitFor(() =>
      expect(
        screen.queryByText("Aucune pièce déposée depuis 3 jours : relancer ?"),
      ).not.toBeInTheDocument(),
    );
  });
});

/* Relancer le client est une
   écriture du dossier (mail parti, trace au journal), que le serveur refuse
   au responsable conformité. L'encart propose un geste : il ne se rend pas. */
describe("la relance proposée ne s'offre pas au responsable conformité", () => {
  it("l'encart ne se rend pas", async () => {
    const lire = vi.spyOn(apiDepot, "etatRelanceProposee").mockResolvedValue(etat());
    const { container } = renderAvecQuery(<RelanceProposeeEncart personneId="p1" />, false);
    await waitFor(() => expect(lire).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
