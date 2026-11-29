/**
 * L'exemplaire signé se dépose sur la ligne du document. Sans Yousign, « Télécharger »
 * servait le PDF non signé et le
 * scan n'avait d'autre place que le Drive, sans lien avec le document.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { GestesDocument } from "@/components/crm/GestesDocument";
import * as apiReglementaire from "@/lib/api-reglementaire";

describe("GestesDocument : dépôt de l'exemplaire signé", () => {
  it("ne se propose que quand le serveur le dit", () => {
    render(<GestesDocument documentId="d1" titre="DER" />);
    expect(screen.queryByRole("button", { name: /Déposer l'exemplaire signé/ })).toBeNull();
  });

  it("dépose le fichier choisi puis fait relire la ligne", async () => {
    const deposer = vi
      .spyOn(apiReglementaire, "deposerExemplaireSigne")
      .mockResolvedValue({} as apiReglementaire.DocumentGenere);
    const relire = vi.fn();
    render(
      <GestesDocument documentId="d1" titre="DER" depotExemplaire onExemplaireDepose={relire} />,
    );
    expect(screen.getByRole("button", { name: "Déposer l'exemplaire signé de DER" })).toHaveTextContent("Déposer");

    const scan = new File(["%PDF-1.4"], "der-signe.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Exemplaire signé de DER"), { target: { files: [scan] } });

    await waitFor(() => expect(deposer).toHaveBeenCalledWith("d1", scan));
    await waitFor(() => expect(relire).toHaveBeenCalled());
  });
});
