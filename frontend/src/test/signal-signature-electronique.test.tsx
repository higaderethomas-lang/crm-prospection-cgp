/**
 * Le signal d'un envoi en signature parti sans Yousign : la phrase du
 * serveur, et le lien vers la rubrique du
 * compte Yousign dans Réglages.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { SignalSignatureElectronique } from "@/components/commun/SignalSignatureElectronique";

describe("SignalSignatureElectronique", () => {
  it("rend la phrase du serveur et le lien vers Réglages > Compte > Signature électronique", () => {
    // Un `<Link>` : la navigation interne veut un routeur autour.
    render(
      <SignalSignatureElectronique message="Aucune signature électronique configurée : les documents se signent hors outil." />,
      { wrapper: MemoryRouter },
    );
    expect(screen.getByText(/Aucune signature électronique configurée/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Ouvrir les réglages de signature électronique" }),
    ).toHaveAttribute("href", "/reglages?section=compte&rubrique=signature-electronique");
  });
});
