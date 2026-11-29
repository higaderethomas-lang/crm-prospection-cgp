/**
 * Le business potentiel se crée depuis le pipe : l'avancée vers R1 ou R2
 * d'une fiche sans business ouvre la saisie d'elle-même. Et un client ne passe pas en R2 sans business : ni
 * « Confirmer » ni l'envoi du mail ne partent tant qu'aucune ligne ouverte
 * n'existe (le serveur redouble la règle, 409 `business_requis`).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { MoveStepModal } from "@/components/crm/MoveStepModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiReglages from "@/lib/api-reglages";
import type { EtapeOpportunite, Prospect } from "@/lib/api-types";

const LIGNE = {
  id: "bp1", domaine: "epargne", affaire_id: null, montant_pu: 50000,
  montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0,
};

function prospect(etape: EtapeOpportunite): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "LEBRUN", prenom: "Pierre",
    telephone: null, email: "pierre.lebrun@exemple.fr", conseiller_id: null, conseiller_nom: null,
    etape, date_prochain_rdv: null, heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null,
    profil: { objectifs: [] }, photo_url: null,
    rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  };
}

function rendre(etape: EtapeOpportunite, direction: "forward" | "backward" = "forward") {
  const onConfirm = vi.fn().mockResolvedValue(undefined);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <MoveStepModal prospect={prospect(etape)} direction={direction} onClose={() => {}} onConfirm={onConfirm} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onConfirm;
}

function choisirUneDate() {
  fireEvent.click(screen.getByText("Choisir une date"));
  const jours = screen.getAllByRole("gridcell").filter((c) => !c.hasAttribute("aria-disabled"));
  fireEvent.click(jours[jours.length - 1]);
}

const titreSaisie = () => screen.queryByText("Ajouter un business potentiel");

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u1", email: "conseiller@exemple.fr", nom: "GARNIER", prenom: "Hélène",
    role_global: null,
  });
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false, motif: "boite_non_connectee", jours: [],
  });
});

describe("Le déplacement ouvre la création du business", () => {
  it("R0 vers R1 sans business : la saisie s'ouvre d'elle-même, le R1 reste libre", async () => {
    vi.spyOn(api, "listerPotentiels").mockResolvedValue({ elements: [] } as never);
    rendre("r0");
    expect(await screen.findByText("Ajouter un business potentiel")).toBeInTheDocument();
    expect(screen.queryByText("Créez le business potentiel pour passer en R2.")).toBeNull();
  });

  it("R1 vers R2 sans business : la saisie s'ouvre, ni Confirmer ni le mail ne partent", async () => {
    vi.spyOn(api, "listerPotentiels").mockResolvedValue({ elements: [] } as never);
    const onConfirm = rendre("r1");
    expect(await screen.findByText("Ajouter un business potentiel")).toBeInTheDocument();
    // La saisie refermée sans rien créer, la garde tient toujours.
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(await screen.findByText("Créez le business potentiel pour passer en R2.")).toBeInTheDocument();
    expect(screen.getByText("Obligatoire pour passer en R2")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Envoyer et confirmer/ })).toBeNull();
    choisirUneDate();
    const confirmer = screen.getByRole("button", { name: /Confirmer/ });
    expect(confirmer).toBeDisabled();
    fireEvent.click(confirmer);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("R1 vers R2 avec un business : pas de saisie d'office, la date suffit", async () => {
    vi.spyOn(api, "listerPotentiels").mockResolvedValue({ elements: [LIGNE] } as never);
    rendre("r1");
    expect(await screen.findByText("PU 50 000 €")).toBeInTheDocument();
    expect(titreSaisie()).toBeNull();
    expect(screen.queryByText("Créez le business potentiel pour passer en R2.")).toBeNull();
    choisirUneDate();
    expect(screen.getByRole("button", { name: /Confirmer/ })).toBeEnabled();
  });

  it("un recul n'ouvre rien", async () => {
    vi.spyOn(api, "listerPotentiels").mockResolvedValue({ elements: [] } as never);
    rendre("r2", "backward");
    expect(await screen.findByText("Facultatif")).toBeInTheDocument();
    expect(titreSaisie()).toBeNull();
  });
});
