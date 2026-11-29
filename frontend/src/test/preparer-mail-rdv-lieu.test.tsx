/**
 * Présentiel ou visio, jamais les deux.
 *
 * Le lien de visio, ou l'adresse si le rendez-vous a lieu au domicile de
 * la personne. L'adresse se saisit quand
 * le rendez-vous est en présentiel, le Meet se pose quand il est en visio.
 * Le mail de confirmation et l'invitation d'agenda portent l'un ou l'autre.
 *
 * L'exclusion est STRUCTURELLE : un bouton radio ne peut pas tenir les deux.
 * Elle est doublée au serveur (422), parce qu'un front n'autorise rien.
 *
 * Aucun lieu choisi reste possible : c'est le comportement historique,
 * une invitation d'agenda sans Meet ni adresse.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PreparerMailRdv } from "@/components/crm/PreparerMailRdv";
import * as apiLienDepot from "@/lib/api-lien-depot";
import * as apiConformite from "@/lib/api-conformite";
import * as apiMails from "@/lib/api-mails";
import type { Moi } from "@/lib/api";
import type { ReglagesMailsRdv } from "@/lib/api-reglages";

vi.mock("@/hooks/useMoi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useMoi")>()),
  useMoi: (): { data: Moi } => ({
    data: {
      id: "cgp-1",
      email: "w.bouvier@exemple.fr",
      nom: "Bouvier",
      prenom: "Wilfrid",
      role_global: null,
      telephone: "06 12 34 56 78",
    },
  }),
}));

vi.mock("@/hooks/useReglages", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useReglages")>()),
  useReglagesMailsRdv: (): { data: ReglagesMailsRdv } => ({
    data: {
      signature: {
        texte: "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier",
        personnalisee: false,
        html: "Wilfrid BOUVIER",
        structuree: null,
        mentions_cabinet: "",
      },
      variables: [],
      modeles: [
        {
          cle: "r0",
          libelle: "Bilan patrimonial",
          objet: "Bilan patrimonial",
          corps: "{bonjour_prenom}\n\nÉchange du {date}.\n\n{signature}",
          personnalise: false,
          maj_le: null,
        },
      ],
    },
  }),
}));

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const props = {
  personneId: "p1",
  email: "l.martin@exemple.fr",
  prenom: "Luc",
  nom: "Martin",
  dateRdv: "2026-08-20",
  heureRdv: "14:30",
  etape: "r0" as const,
};

const mailEnvoye = {
  id: "m1",
  destinataire: "l.martin@exemple.fr",
  sujet: "Objet",
  envoye_le: "2026-08-19T09:00:00Z",
};

async function ouvrirEtCocherAgenda() {
  renderAvecQuery(<PreparerMailRdv {...props} />);
  fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
  const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
  fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
  return corps;
}

beforeEach(() => {
  vi.restoreAllMocks();
    // Les rappels de conformité viennent du serveur :
  // doublés vides, le repli local sert et les assertions existantes tiennent.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue({
    etat: "vivant",
    cree_le: "2026-08-19T09:00:00Z",
    expire_le: "2026-10-19T09:00:00Z",
    ouvert_le: null,
    revocable: true,
    chemin: "/depot/jeton-vivant",
    nb_pieces_recues: 0,
    derniere_piece_le: null,
  });
});

describe("PreparerMailRdv, lieu du rendez-vous", () => {
  it("aucun lieu n'est choisi d'avance : le conseiller tranche", async () => {
    await ouvrirEtCocherAgenda();
    expect(screen.getByLabelText("Présentiel")).not.toBeChecked();
    expect(screen.getByLabelText(/Visio/)).not.toBeChecked();
  });

  it("le présentiel demande l'adresse et la pose dans le mail", async () => {
    const corps = await ouvrirEtCocherAgenda();
    fireEvent.click(screen.getByLabelText("Présentiel"));

    fireEvent.change(screen.getByLabelText(/Adresse du rendez-vous/), {
      target: { value: "12 rue de la Paix, 75002 Paris" },
    });

    expect(corps.value).toContain("Adresse du rendez-vous : {adresse}");
    // Avant la signature : l'adresse ne se lit pas sous les mentions légales.
    expect(corps.value.indexOf("{adresse}")).toBeLessThan(
      corps.value.indexOf("{signature}"),
    );
  });

  it("l'adresse part avec l'invitation, sans visio", async () => {
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue(mailEnvoye);
    await ouvrirEtCocherAgenda();
    fireEvent.click(screen.getByLabelText("Présentiel"));
    fireEvent.change(screen.getByLabelText(/Adresse du rendez-vous/), {
      target: { value: "12 rue de la Paix, 75002 Paris" },
    });

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() => expect(envoi).toHaveBeenCalled());
    expect(envoi.mock.calls[0][1].agenda).toEqual({
      date_rdv: "2026-08-20",
      heure_rdv: "14:30",
      // L'étape de la modale colore l'événement.
      etape: "r0",
      avec_visio: false,
      adresse: "12 rue de la Paix, 75002 Paris",
    });
  });

  it("la visio pose le Meet et AUCUNE adresse ne part", async () => {
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue(mailEnvoye);
    const corps = await ouvrirEtCocherAgenda();
    fireEvent.click(screen.getByLabelText(/Visio/));

    expect(corps.value).toContain("Lien de la visioconférence : {lien_visio}");
    expect(screen.queryByLabelText(/Adresse du rendez-vous/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() => expect(envoi).toHaveBeenCalled());
    expect(envoi.mock.calls[0][1].agenda).toEqual({
      date_rdv: "2026-08-20",
      heure_rdv: "14:30",
      // L'étape de la modale colore l'événement.
      etape: "r0",
      avec_visio: true,
    });
  });

  it("basculer de présentiel à visio retire l'ancre d'adresse du corps", async () => {
    /* LES DEUX NE COEXISTENT JAMAIS : une adresse restée dans le mail avec
       un lien Meet ne dit pas au client où se rendre. */
    const corps = await ouvrirEtCocherAgenda();
    fireEvent.click(screen.getByLabelText("Présentiel"));
    fireEvent.change(screen.getByLabelText(/Adresse du rendez-vous/), {
      target: { value: "12 rue de la Paix" },
    });

    fireEvent.click(screen.getByLabelText(/Visio/));

    expect(corps.value).not.toContain("{adresse}");
    expect(corps.value).toContain("{lien_visio}");
  });

  it("basculer de visio à présentiel retire l'ancre du Meet", async () => {
    const corps = await ouvrirEtCocherAgenda();
    fireEvent.click(screen.getByLabelText(/Visio/));

    fireEvent.click(screen.getByLabelText("Présentiel"));

    expect(corps.value).not.toContain("{lien_visio}");
    expect(corps.value).toContain("{adresse}");
  });

  it("décocher l'invitation efface le lieu et ses deux ancres", async () => {
    const corps = await ouvrirEtCocherAgenda();
    const avant = corps.value;
    fireEvent.click(screen.getByLabelText("Présentiel"));

    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));

    expect(corps.value).toBe(avant);
    expect(screen.queryByLabelText(/Adresse du rendez-vous/)).not.toBeInTheDocument();
  });

  it("présentiel sans adresse saisie : rien n'est promis au client", async () => {
    /* L'adresse est facultative : le conseiller peut la donner de vive voix.
       Le serveur retire alors la ligne de l'ancre au lieu d'envoyer
       « {adresse} » en clair. */
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue(mailEnvoye);
    await ouvrirEtCocherAgenda();
    fireEvent.click(screen.getByLabelText("Présentiel"));

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() => expect(envoi).toHaveBeenCalled());
    expect(envoi.mock.calls[0][1].agenda).toEqual({
      date_rdv: "2026-08-20",
      heure_rdv: "14:30",
      // L'étape de la modale colore l'événement.
      etape: "r0",
      avec_visio: false,
    });
  });
});
