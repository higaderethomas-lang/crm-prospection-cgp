/**
 * Sélecteur d'heure (SelecteurHeureRdv) dans les deux
 * modales sans couverture dédiée jusqu'ici : planification (promotion d'un
 * lead) et report d'un rendez-vous existant.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import { ReporterRdvModal } from "@/components/crm/ReporterRdvModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiReglages from "@/lib/api-reglages";
import type { Lead, Prospect } from "@/lib/api-types";
import { poserUneDate } from "./aide-selecteur-date";

beforeEach(() => {
  vi.restoreAllMocks();
  // Les rappels de conformité viennent du serveur : doublés
  // vides pour la garde fetch, le repli local sert.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  // Les deux modales montent le bloc mail (identité du CGP et modèles) et,
  // dès que le sélecteur de date s'ouvre, la grille d'agenda. Seule l'heure
  // transmise est jugée ici : identité minimale, modèles vides, boîte
  // déclarée non connectée pour que la grille reste repliée.
  vi.spyOn(api, "moi").mockResolvedValue({
    id: "u1",
    email: "wilfrid@cabinet.test",
    nom: "BOUVIER",
    prenom: "Wilfrid",
    role_global: null,
  });
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false,
    motif: "boite_non_connectee",
    jours: [],
  });
});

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

function prospect(): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Martin", prenom: "Luc",
    telephone: "06 10 20 30 40", email: "l.martin@exemple.fr",
    conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: "2026-08-05", heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", profil: { objectifs: [] },
    statut_opportunite: "en_cours", issue_perte: null, commentaire_perte: null,
    date_relance: null,
    photo_url: null, rdv_manque: false, derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  };
}

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function choisirHeure(h: string, m: string) {
  fireEvent.keyDown(screen.getByRole("combobox", { name: "Heure" }), { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: `${h} h` }));
  fireEvent.keyDown(screen.getByRole("combobox", { name: "Minute" }), { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: m }));
}

/* Sans garde, « Mickael BUISSON - - » quand le lead
   n'a pas de téléphone. Le séparateur ne précède qu'une coordonnée. */
describe("PlanifierRDVModal : le sous-titre", () => {
  it.each([
    ["06 10 20 30 40", null, /^Julien PETIT - .*06 10 20 30 40/],
    [null, "julien@petit.test", /^Julien PETIT - julien@petit\.test$/],
    [null, null, /^Julien PETIT$/],
  ])("téléphone %s, email %s", (telephone, email, attendu) => {
    renderAvecQuery(
      <PlanifierRDVModal lead={{ ...lead(), telephone, email }} onClose={() => {}} onConfirm={vi.fn()} />,
    );
    expect(screen.getByRole("dialog")).toHaveAccessibleDescription(attendu);
  });
});

describe("SelecteurHeureRdv dans PlanifierRDVModal et ReporterRdvModal", () => {
  it("PlanifierRDVModal transmet l'heure choisie", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <PlanifierRDVModal lead={lead()} onClose={() => {}} onConfirm={onConfirm} />,
    );
    poserUneDate();
    choisirHeure("09", "10");
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    // onConfirm(leadId, dateRDV, heureRDV, etape) : heureRDV en 3e position.
    expect(onConfirm.mock.calls[0][2]).toBe("09:10");
  });

  it("ReporterRdvModal transmet l'heure choisie", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    renderAvecQuery(
      <ReporterRdvModal prospect={prospect()} onClose={() => {}} onConfirm={onConfirm} />,
    );
    poserUneDate();
    choisirHeure("16", "40");
    fireEvent.click(screen.getByRole("button", { name: /Reporter/ }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalled());
    expect(onConfirm.mock.calls[0][2]).toBe("16:40");
  });

  it("ReporterRdvModal dit l'heure du rendez-vous actuel, comme la carte", () => {
    renderAvecQuery(
      <ReporterRdvModal
        prospect={{ ...prospect(), heure_prochain_rdv: "10:00:00" }}
        onClose={() => {}} onConfirm={vi.fn()}
      />,
    );
    expect(screen.getByText(/RDV actuel le 05\/08\/2026 à 10h/)).toBeInTheDocument();
  });
});
