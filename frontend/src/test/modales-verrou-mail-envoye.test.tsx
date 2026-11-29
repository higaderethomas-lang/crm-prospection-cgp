/**
 * Verrou des modales quand un mail est parti.
 *
 * Le problème : le CGP prépare le rendez-vous, envoie le mail au client,
 * puis ferme la modale d'un clic à côté sans confirmer. Le client a reçu
 * une convocation, le CRM n'en sait rien - il reste un lead, ou une étape
 * en arrière.
 *
 * Ce que ces tests tiennent : une fois le mail parti, Échap et le clic sur
 * l'overlay ne ferment plus, et le bouton de sortie se demande DEUX fois.
 * Il n'est jamais supprimé : le serveur peut refuser la confirmation
 * (conformité incomplète), et le CGP n'aurait alors plus de sortie.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiConformite from "@/lib/api-conformite";
import { poserUneDate } from "./aide-selecteur-date";

const onEnvoyeRef: { current: (() => void) | null } = { current: null };

/** Le bloc de préparation du mail est remplacé par un bouton nu : ce test
 *  porte sur le VERROU de la modale, pas sur l'envoi lui-même (couvert par
 *  preparer-mail-rdv.test.tsx). */
vi.mock("@/components/crm/PreparerMailRdv", () => ({
  PreparerMailRdv: ({ onEnvoye }: { onEnvoye?: () => void }) => {
    onEnvoyeRef.current = onEnvoye ?? null;
    return (
      <button type="button" onClick={() => onEnvoye?.()}>
        Simuler l'envoi
      </button>
    );
  },
}));

const LEAD = {
  id: "l1",
  prenom: "Camille",
  nom: "ROUX",
  email: "camille@exemple.fr",
  telephone: "0600000000",
};

function rendre(onClose = vi.fn(), onConfirm = vi.fn().mockResolvedValue(undefined)) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <PlanifierRDVModal
        lead={LEAD as never}
        onClose={onClose}
        onConfirm={onConfirm}
      />
    </QueryClientProvider>,
  );
  return { onClose, onConfirm };
}

beforeEach(() => {
  vi.restoreAllMocks();
  onEnvoyeRef.current = null;
  // Poser la date ouvre le sélecteur, qui monte la grille d'agenda et
  // interroge les créneaux Google. Ces tests portent sur le verrou de la
  // modale : boîte déclarée non connectée, la grille reste repliée.
    // Les rappels de conformité viennent du serveur :
  // doublés vides, le repli local sert et les assertions existantes tiennent.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false,
    motif: "boite_non_connectee",
    jours: [],
  });
});

describe("verrou après envoi du mail", () => {
  it("avant l'envoi, Échap ferme normalement", () => {
    const { onClose } = rendre();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("après l'envoi, Échap ne ferme plus", () => {
    const { onClose } = rendre();
    fireEvent.click(screen.getByRole("button", { name: /Simuler l'envoi/ }));
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("après l'envoi, la modale dit pourquoi elle ne se ferme plus", async () => {
    /** Un verrou muet se vit comme un bug. */
    rendre();
    fireEvent.click(screen.getByRole("button", { name: /Simuler l'envoi/ }));
    expect(
      await screen.findByText("Mail envoyé : confirmez la planification."),
    ).toBeInTheDocument();
  });

  it("la sortie se demande deux fois, et reste possible", async () => {
    /** Jamais supprimée : le serveur peut refuser la confirmation, le CGP
     *  n'aurait alors plus aucune sortie. */
    const { onClose } = rendre();
    fireEvent.click(screen.getByRole("button", { name: /Simuler l'envoi/ }));

    const sortie = await screen.findByRole("button", {
      name: "Fermer sans enregistrer",
    });
    fireEvent.click(sortie);
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.click(
      await screen.findByRole("button", { name: "Confirmer l'abandon" }),
    );
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("confirmer reste le chemin normal", async () => {
    const { onConfirm } = rendre();
    poserUneDate();
    fireEvent.click(screen.getByRole("button", { name: /Simuler l'envoi/ }));
    fireEvent.click(screen.getByRole("button", { name: /Confirmer$/ }));
    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
  });
});
