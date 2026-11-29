/**
 * UN LEAD SE SUPPRIME depuis son tiroir, dans l'onglet Leads.
 *
 * Sans ce bouton, un lead saisi deux fois, ou sur un mauvais nom, resterait
 * à vie.
 *
 * LA MÊME ROUTE que la suppression de fiche (`DELETE /personnes/{id}`) : un
 * lead EST une personne, et lui en donner une seconde aurait fait deux jeux
 * de garde-fous à tenir d'accord. Une fiche qui porte
 * une trace opposable s'archive au lieu d'être refusée, et la confirmation
 * le dit d'avance (`GET /personnes/{id}/suppression`).
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const supprimerSociete = vi.fn();
// L'aperçu de la suppression, lu à l'ouverture de la
// confirmation.
const apercuSuppression = vi.fn();
// Ce que `/moi` ajoute au conseiller par défaut (la capacité d'écrire).
let moiEnPlus: Record<string, unknown> = {};
const erreurs = vi.fn();
vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  supprimerSociete: (id: string) => supprimerSociete(id),
  apercuSuppression: (id: string) => apercuSuppression(id),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  listerInteractions: () => Promise.resolve({ elements: [] }),
  listerAppelsLead: () => Promise.resolve([]),
  referentielConseillers: () => Promise.resolve({ elements: [] }),
  // Le tiroir monte `useMoi` pour l'état du bouton « Enrichir ». Rien ici ne
  // juge ce bouton : un conseiller sans clé d'enrichissement suffit, et l'appel ne
  // part pas sur le réseau.
  moi: () => Promise.resolve({
    ...moiEnPlus,
    id: "u1", email: "dev@crm.local", nom: "Dev", prenom: "Compte",
    role_global: null,
  }),
}));

import { LeadDetailDrawer } from "@/components/crm/LeadDetailDrawer";
import type { Lead } from "@/lib/api-types";

const leadDeTest: Lead = {
  id: "l1", civilite: "M.", nom: "Klein", prenom: "Serge",
  date_naissance: null, telephone: null, email: null,
  origine: "cold_call", statut_lead: "nouveau", archive: false,
  conseiller_id: null, conseiller_nom: null,
  titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
  import_lot_id: null, date_relance: null, statut_lead_depuis: null,
  created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
};

function afficher(onOpenChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LeadDetailDrawer lead={leadDeTest} open onOpenChange={onOpenChange} />
    </QueryClientProvider>,
  );
  return onOpenChange;
}

/** Ouvrir le tiroir, cliquer « Supprimer le lead », attendre l'aperçu,
 *  puis confirmer. */
async function supprimer() {
  fireEvent.click(screen.getByRole("button", { name: "Supprimer le lead" }));
  const confirmation = await screen.findByRole("button", { name: "Supprimer" });
  await waitFor(() => expect(confirmation).toBeEnabled());
  fireEvent.click(confirmation);
}

beforeEach(() => {
  supprimerSociete.mockReset().mockResolvedValue(undefined);
  apercuSuppression.mockReset().mockResolvedValue({
    mode: "suppression", supprimes: { interactions: 2 }, conserves: {}, refus: null,
  });
  erreurs.mockReset();
});

describe("Supprimer un lead", () => {
  it("DEMANDE CONFIRMATION, en nommant le lead", async () => {
    /** Un geste irréversible ne part pas au premier clic. Le nom est celui
     *  ENREGISTRÉ, pas celui du formulaire : une correction non enregistrée
     *  annoncerait la suppression d'un nom qui n'existe nulle part. */
    afficher();
    /* Le champ se vise par sa valeur : le `<Label>` du tiroir n'est relié à
       aucun contrôle (dette d'origine du composant), et `getByLabelText`
       échoue donc dessus. */
    fireEvent.change(screen.getByDisplayValue("Klein"), {
      target: { value: "Erreur de saisie" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Supprimer le lead" }));

    expect(
      await screen.findByText("Supprimer la fiche de Serge KLEIN ?"),
    ).toBeInTheDocument();
    // Ce qui part, dit par le serveur avant le clic.
    expect(
      await screen.findByText(/Toutes ses informations seront supprimées : 2 interactions\./),
    ).toBeInTheDocument();
    expect(apercuSuppression).toHaveBeenCalledWith("l1");
    // Rien n'est parti tant que personne n'a confirmé.
    expect(supprimerSociete).not.toHaveBeenCalled();
  });

  it("une fiche tracée s'ARCHIVE : la confirmation le dit", async () => {
    /** Plus de 409 `fiche_utilisee` : la fiche s'archive. */
    apercuSuppression.mockResolvedValue({
      mode: "archivage", supprimes: {}, conserves: { criblage: 1 }, refus: null,
    });
    afficher();

    fireEvent.click(screen.getByRole("button", { name: "Supprimer le lead" }));

    expect(
      await screen.findByText(/Elle disparaîtra de vos listes, du pipe et de l'agenda\. 1 correspondance au registre des gels est conservée 5 ans/),
    ).toBeInTheDocument();
  });

  it("confirmé, il part et le tiroir se ferme", async () => {
    const onOpenChange = afficher();

    await supprimer();

    await waitFor(() => expect(supprimerSociete).toHaveBeenCalledWith("l1"));
    // APRÈS la suppression : ouvert sur une ligne qui n'existe plus, le
    // tiroir montrerait un formulaire dont chaque enregistrement partirait
    // en 404.
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });

  it("refus du serveur : le tiroir RESTE, et dit pourquoi", async () => {
    /** Un refus qui n'était pas là à l'aperçu (un rattachement posé
     *  entre-temps, par exemple) : fermer le tiroir sur un échec ferait
     *  croire à une suppression faite. */
    const onOpenChange = afficher();
    supprimerSociete.mockRejectedValue(
      new Error("Cette personne dirige ou signe pour une société"),
    );

    await supprimer();

    // Le refus se lit dans le pied du tiroir.
    await screen.findByRole("status");
    expect(onOpenChange).not.toHaveBeenCalled();
  });

  it("le responsable conformité lit le tiroir sans rien pouvoir y écrire", async () => {
    /** Il ne doit pas supprimer le lead d'une conseillère. Le serveur
     *  refuse ; le tiroir n'offre pas le geste. */
    moiEnPlus = { ecrit_les_dossiers: false };
    try {
      afficher();
      await waitFor(() =>
        expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull(),
      );
      expect(screen.queryByRole("button", { name: "Supprimer le lead" })).toBeNull();
      expect(screen.getByDisplayValue("Serge")).toBeDisabled();
    } finally {
      moiEnPlus = {};
    }
  });
});
