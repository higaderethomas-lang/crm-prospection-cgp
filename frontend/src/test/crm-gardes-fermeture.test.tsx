/**
 * Garde anti-fermeture pendant l'écriture : Échap et le
 * clic sur l'overlay contournaient le disabled={saving} du bouton Annuler.
 * ReporterRdvModal, PerteModal et NoShowModal l'avaient déjà ; la même
 * garde couvre désormais MoveStepModal, PlanifierRDVModal, la modale de
 * rendez-vous libre de la fiche et l'import de leads.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { MoveStepModal } from "@/components/crm/MoveStepModal";
import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";
import { RendezVousSection } from "@/components/crm/RendezVousSection";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiReglages from "@/lib/api-reglages";
import type { ImporterLeadsReponse, Lead, Prospect } from "@/lib/api-types";
import { poserUneDate } from "./aide-selecteur-date";

const enSuspens = () => vi.fn(() => new Promise<never>(() => {}));

beforeEach(() => {
  vi.restoreAllMocks();
  // Les rappels de conformité viennent de l'API : doublés
  // vides pour la garde fetch, le repli local sert.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  // Poser une date monte la grille de l'agenda, qui interroge les créneaux
  // Google semaine par semaine. Ce sont les gardes de fermeture qui se
  // jugent ici : boîte déclarée non connectée, la grille reste repliée.
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false, motif: "boite_non_connectee", jours: [],
  });
  // Les blocs mail des deux modales lisent l'identité du CGP et sa signature,
  // et la checklist de conformité charge les assureurs. Doublés au minimum.
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u1", email: "dev@crm.local", nom: "Dev", prenom: "Compte",
    role_global: null,
  });
  vi.spyOn(api, "verifierDoublons").mockResolvedValue({ doublons: [] });
  // La modale d'avancement lit les business potentiels de la fiche :
  // une fiche sans ligne.
  vi.spyOn(api, "listerPotentiels").mockResolvedValue({ elements: [] } as never);
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
});

function prospect(): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Martin", prenom: "Luc",
    telephone: "06 10 20 30 40", email: "l.martin@exemple.fr",
    conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: null, heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", profil: { objectifs: [] },
    statut_opportunite: "en_cours", issue_perte: null, commentaire_perte: null,
    date_relance: null,
    photo_url: null, rdv_manque: false, derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  };
}

function lead(): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Petit", prenom: "Julien",
    date_naissance: null, telephone: "06 10 20 30 40", email: null,
    origine: "cold_call", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  } as Lead;
}

function choisirDateCalendrier() {
  fireEvent.click(screen.getByText("Choisir une date"));
  const jours = screen
    .getAllByRole("gridcell")
    .filter((c) => !c.hasAttribute("aria-disabled"));
  fireEvent.click(jours[jours.length - 1]);
}

describe("gardes anti-fermeture pendant l'écriture", () => {
  it("MoveStepModal ne se ferme pas par Échap pendant l'envoi", async () => {
    const onClose = vi.fn();
    // Provider requis depuis que la modale charge la checklist de
    // conformité.
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MoveStepModal
          prospect={prospect()}
          direction="backward"
          onClose={onClose}
          onConfirm={enSuspens()}
        />
      </QueryClientProvider>,
    );
    choisirDateCalendrier();
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Annuler/ })).toBeDisabled(),
    );

    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("PlanifierRDVModal ne se ferme pas par Échap pendant l'envoi", async () => {
    const onClose = vi.fn();
    // Provider requis depuis que le bloc mail génère le lien de dépôt.
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <PlanifierRDVModal lead={lead()} onClose={onClose} onConfirm={enSuspens()} />
      </QueryClientProvider>,
    );
    poserUneDate();
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Annuler/ })).toBeDisabled(),
    );

    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  /* La fenêtre « Ajouter un rendez-vous » de la fiche n'existe plus ;
     celle du report d'une ligne garde la même garde. */
  it("la modale de report d'une ligne de la fiche ne se ferme pas par Échap pendant l'envoi", async () => {
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({
      elements: [{
        id: "r1", type: "strategie", date_prevue: "2099-01-05", heure_prevue: null,
        statut: "planifie", motif_non_honore: null, commentaire: null, titre: null,
        created_at: "2026-08-03T09:00:00Z",
      }],
    });
    vi.spyOn(api, "reporterRendezVous").mockImplementation(
      () => new Promise<never>(() => {}),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <RendezVousSection personneId="p1" />
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Reporter" }));
    poserUneDate();
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: "Reporter" }),
    );
    await waitFor(() =>
      expect(within(screen.getByRole("dialog")).getByRole("button", { name: /Annuler/ })).toBeDisabled(),
    );

    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.getByText("Reporter le rendez-vous", { selector: "h2" })).toBeInTheDocument();
  });

  it("ImportLeadsModal ne se ferme pas par Échap pendant l'import", async () => {
    const onClose = vi.fn();
    render(
      <ImportLeadsModal
        open={true}
        onClose={onClose}
        onImport={enSuspens() as unknown as () => Promise<ImporterLeadsReponse>}
        conseillers={[{ id: "c1", nom: "Martin", prenom: "Tristan", cabinet_ids: [] }]}
        cabinets={[]}
      />,
    );
    // Conseiller obligatoire, à choisir avant l'import.
    // Un seul conseiller offert : il est pris.
    fireEvent.change(screen.getByRole("textbox"), {
      target: {
        value: "Nom;Prénom;Téléphone;Email\nMartin;Luc;06 10 20 30 40;l.martin@exemple.fr",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Prévisualiser/ }));
    const importer = screen.getByRole("button", { name: /^Importer$/ });
    await waitFor(() => expect(importer).toBeEnabled());
    fireEvent.click(importer);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Retour/ })).toBeDisabled(),
    );

    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });
});
