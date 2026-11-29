/**
 * Sur la carte du kanban, le nom
 * du client devient le lien vers sa fiche (souligné au survol, atteint au
 * clavier) ; le bouton « Fiche » disparaît. Avancer et reculer restent.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { ProspectCard } from "@/components/crm/ProspectCard";
import type { Prospect } from "@/lib/api-types";

function prospect(): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Lebrun", prenom: "Pierre",
    telephone: null, email: null, conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: "2026-08-21", heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null,
    profil: { objectifs: [] }, photo_url: null,
    rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
  };
}

function rendre(onMoveStep = vi.fn()) {
  render(
    <MemoryRouter initialEntries={["/crm"]}>
      <Routes>
        <Route
          path="/crm"
          element={
            <ProspectCard
              prospect={prospect()} etape="r1" onMoveStep={onMoveStep}
              lienFiche="/prospect/p1/fiche?retour=pipe"
            />
          }
        />
        <Route path="/prospect/:id/fiche" element={<p>Fiche de Pierre</p>} />
      </Routes>
    </MemoryRouter>,
  );
  return onMoveStep;
}

describe("Le nom de la carte mène à la fiche", () => {
  it("le nom est un lien vers la fiche, atteignable au clavier", () => {
    rendre();
    const lien = screen.getByRole("link", { name: "Pierre LEBRUN" });
    expect(lien).toHaveAttribute("href", "/prospect/p1/fiche?retour=pipe");
    expect(lien.className).toContain("hover:underline");
    expect(lien.className).toContain("focus-visible:underline");
    // Un lien natif : Tab le trouve, il ne se glisse pas à la place de la carte.
    expect(lien.tabIndex).toBe(0);
    expect(lien).toHaveAttribute("draggable", "false");
  });

  it("cliquer le nom ne déplie pas la carte, et ouvre la fiche", () => {
    rendre();
    const declencheur = screen.getByRole("button", { name: /Pierre LEBRUN/ });
    const lien = screen.getByRole("link", { name: "Pierre LEBRUN" });
    // Navigation retenue : on regarde la carte au moment du clic.
    lien.addEventListener("click", (e) => e.preventDefault(), { once: true });
    fireEvent.click(lien);
    expect(declencheur).toHaveAttribute("aria-expanded", "false");
    // Le lien n'est pas englobé par un `role="button"` (lecteurs d'écran).
    expect(lien.closest("[role=button]")).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "Pierre LEBRUN" }));
    expect(screen.getByText("Fiche de Pierre")).toBeInTheDocument();
  });

  it("dépliée, la carte n'a plus de bouton « Fiche » ; avancer et reculer restent", () => {
    const onMoveStep = rendre();
    const declencheur = screen.getByRole("button", { name: /Pierre LEBRUN/ });
    fireEvent.click(declencheur);
    expect(declencheur).toHaveAttribute("aria-expanded", "true");
    expect(screen.queryByRole("button", { name: "Fiche" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Avancer" }));
    fireEvent.click(screen.getByRole("button", { name: "Reculer" }));
    expect(onMoveStep.mock.calls).toEqual([["p1", "forward"], ["p1", "backward"]]);
  });
});
