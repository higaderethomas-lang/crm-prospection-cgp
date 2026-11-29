/**
 * Repli du composant commun d'état de pièce : tous
 * ses appelants CASTENT un statut venu du serveur
 * (`HistoriqueQuestionnaires`, `DocumentsDeLActe`, ...), donc un statut que
 * ce front ne connaît pas encore (back plus récent) rendait un badge SANS
 * libellé - `LIBELLES[etat]` undefined. Mieux vaut un slug qu'un silence
 * (règle de `lcbft.libelles_des_erreurs`, côté back).
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import {
  BadgeEtatDocument,
  type EtatPiece,
} from "@/components/crm/BadgeEtatDocument";

describe("BadgeEtatDocument", () => {
  it("un état connu garde son libellé et sa date", () => {
    render(<BadgeEtatDocument etat="signe" date="2026-03-01" />);
    expect(screen.getByText(/^Signé le /)).toBeInTheDocument();
  });

  it("un état inconnu rend son slug en neutre, jamais un badge vide", () => {
    render(<BadgeEtatDocument etat={"statut_neuf" as EtatPiece} />);
    expect(screen.getByText("statut_neuf")).toBeInTheDocument();
  });
});
