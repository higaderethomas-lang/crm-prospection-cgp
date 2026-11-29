/**
 * Filtre de l'onglet Prospects : même patron que FiltreLeads, un seul bouton à liste déroulante
 * au lieu des pastilles alignées. Couvre le libellé du bouton fermé pour
 * chaque valeur de filtre ; l'ouverture du menu Radix n'est pas testée ici,
 * comme FiltreLeads (sans couverture dédiée non plus).
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { FiltreProspects } from "@/components/crm/FiltreProspects";

describe("FiltreProspects", () => {
  it("« Tous » par défaut", () => {
    render(<FiltreProspects etapeFiltre="all" onChoisirEtape={vi.fn()} />);
    expect(screen.getByText("Filtrer : Tous")).toBeInTheDocument();
  });

  it("le libellé court d'une étape sur le bouton fermé", () => {
    render(<FiltreProspects etapeFiltre="r_moins_1" onChoisirEtape={vi.fn()} />);
    expect(screen.getByText("Filtrer : R-1")).toBeInTheDocument();
  });

  it("« Perdus »", () => {
    render(<FiltreProspects etapeFiltre="perdus" onChoisirEtape={vi.fn()} />);
    expect(screen.getByText("Filtrer : Perdus")).toBeInTheDocument();
  });

  // La sortie du pipe qui n'est pas une perte (pause) a sa
  // propre valeur de filtre, disjointe des perdus.
  it("« En pause »", () => {
    render(<FiltreProspects etapeFiltre="en_pause" onChoisirEtape={vi.fn()} />);
    expect(screen.getByText("Filtrer : En pause")).toBeInTheDocument();
  });
});
