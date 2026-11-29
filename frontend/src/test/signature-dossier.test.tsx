/**
 * La modale « Dossier signé ? » : une date de signature (aujourd'hui par
 * défaut, jamais dans le futur) et un commentaire facultatif. Le dossier sort
 * du pipe et se retrouve sous le filtre « Signés ».
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { SignatureDossierModal } from "@/components/crm/SignatureDossierModal";
import { isoAujourdhui } from "@/lib/date-locale";
import type { Prospect } from "@/lib/api-types";

const PROSPECT = {
  id: "p1", civilite: "Mme", nom: "Fontaine", prenom: "Claire",
  telephone: null, email: "claire.fontaine@exemple.fr", conseiller_id: null, conseiller_nom: null,
  etape: "r_sign", date_prochain_rdv: null, heure_prochain_rdv: null,
  potentiel: { montant_pu: 120000, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
  opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null,
  profil: { objectifs: [] }, photo_url: null,
  rdv_manque: false, issue_perte: null, commentaire_perte: null,
  created_at: "2000-01-01T09:00:00Z", updated_at: "2000-01-01T09:00:00Z",
} as unknown as Prospect;

describe("SignatureDossierModal", () => {
  it("ne rend rien sans dossier", () => {
    const { container } = render(<SignatureDossierModal prospect={null} onClose={() => {}} onConfirm={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("dit où le dossier se retrouve", () => {
    render(<SignatureDossierModal prospect={PROSPECT} onClose={() => {}} onConfirm={vi.fn()} />);
    expect(screen.getByText(/Dossier de Claire FONTAINE signé/)).toBeInTheDocument();
    expect(screen.getByText(/filtre « Signés »/)).toBeInTheDocument();
  });

  it("confirme avec la date du jour et le commentaire saisi", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    render(<SignatureDossierModal prospect={PROSPECT} onClose={() => {}} onConfirm={onConfirm} />);
    fireEvent.change(screen.getByLabelText("Commentaire (facultatif)"), { target: { value: "  Signé au cabinet  " } });
    fireEvent.click(screen.getByRole("button", { name: /Marquer signé/ }));
    await waitFor(() => expect(onConfirm).toHaveBeenCalledWith("p1", isoAujourdhui(), "Signé au cabinet"));
  });

  it("sans commentaire, il part à null", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    render(<SignatureDossierModal prospect={PROSPECT} onClose={() => {}} onConfirm={onConfirm} />);
    fireEvent.click(screen.getByRole("button", { name: /Marquer signé/ }));
    await waitFor(() => expect(onConfirm).toHaveBeenCalledWith("p1", isoAujourdhui(), null));
  });

  it("un refus du serveur s'écrit dans la modale", async () => {
    const onConfirm = vi.fn().mockRejectedValue(new Error("refus"));
    render(<SignatureDossierModal prospect={PROSPECT} onClose={() => {}} onConfirm={onConfirm} />);
    fireEvent.click(screen.getByRole("button", { name: /Marquer signé/ }));
    expect(await screen.findByText(/signature du dossier|refus/)).toBeInTheDocument();
  });
});
