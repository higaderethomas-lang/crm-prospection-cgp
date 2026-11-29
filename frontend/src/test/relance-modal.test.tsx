/**
 * RelanceModal : préremplissage de la date depuis le lead à
 * l'ouverture, pour permettre de reprogrammer une relance déjà posée
 * (colonne Action de l'onglet Leads).
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { RelanceModal } from "@/components/crm/RelanceModal";
import type { Lead } from "@/lib/api-types";

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Petit", prenom: "Julien",
    date_naissance: null, telephone: "06 10 20 30 40", email: null,
    origine: "cold_call", statut_lead: "a_rappeler", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  } as Lead;
}

describe("RelanceModal, préremplissage", () => {
  it("date déjà posée : le champ s'ouvre préreempli avec cette date", () => {
    render(
      <RelanceModal lead={lead({ date_relance: "2026-08-20" })} onClose={() => {}} onConfirm={vi.fn()} />,
    );

    expect(screen.getByLabelText(/Date de relance/)).toHaveValue("20/08/2026");
  });

  it("aucune date posée : le champ s'ouvre vide", () => {
    render(
      <RelanceModal lead={lead({ date_relance: null })} onClose={() => {}} onConfirm={vi.fn()} />,
    );

    expect(screen.getByLabelText(/Date de relance/)).toHaveValue("");
  });

  /* « CONFIRMER », PAS « ENREGISTRER » : la modale ne crée rien
     et n'édite aucun formulaire, elle fait passer un lead au statut « à
     rappeler » - le geste de PlanifierRDVModal et de MoveStepModal, qui
     disent tous deux « Confirmer ». */
  it("reprogrammer : Confirmer transmet la nouvelle date choisie", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    render(
      <RelanceModal lead={lead({ date_relance: "2026-08-20" })} onClose={() => {}} onConfirm={onConfirm} />,
    );

    // Une date À VENIR : une relance passée se refuse.
    const future = "2099-08-25";
    fireEvent.change(screen.getByLabelText(/Date de relance/), {
      target: { value: future },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));

    expect(onConfirm).toHaveBeenCalledWith("l1", future);
  });

  /* La date se recopie du lead quand on CHANGE de lead, pas quand le même
     est relu pendant la saisie (dépendances d'effet). */
  it("garde la date tapée quand le même lead est relu, la remplace pour un autre", () => {
    const { rerender } = render(
      <RelanceModal lead={lead({ date_relance: "2026-08-20" })} onClose={() => {}} onConfirm={vi.fn()} />,
    );
    const champ = () => screen.getByLabelText(/Date de relance/) as HTMLInputElement;
    fireEvent.change(champ(), { target: { value: "2099-01-15" } });

    rerender(
      <RelanceModal lead={lead({ date_relance: "2026-08-21" })} onClose={() => {}} onConfirm={vi.fn()} />,
    );
    expect(champ()).toHaveValue("15/01/2099");

    rerender(
      <RelanceModal lead={lead({ id: "l2", date_relance: "2026-09-01" })} onClose={() => {}} onConfirm={vi.fn()} />,
    );
    expect(champ()).toHaveValue("01/09/2026");
  });
});
