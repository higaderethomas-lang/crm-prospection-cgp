/**
 * Lots A et B de la spec 2026-08-12 : le potentiel se lit par étape dans
 * l'entête de colonne, plus par personne sur la carte repliée.
 */
import { describe, expect, it } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { ProspectCard } from "@/components/crm/ProspectCard";
import { StepSummary } from "@/components/crm/StepSummary";
import type { PotentielAgrege, Prospect } from "@/lib/api-types";

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function totaux(surcharges: Partial<PotentielAgrege> = {}): PotentielAgrege {
  return {
    montant_pu: 0,
    montant_pp_annualise: 0,
    montant_ps: 0,
    prime_annuelle_ht: 0,
    ...surcharges,
  };
}

function prospect(surcharges: Partial<Prospect> = {}): Prospect {
  return {
    id: "p1",
    civilite: "M.",
    nom: "Petit",
    prenom: "Vincent",
    telephone: "06 11 22 33 44",
    email: null,
    conseiller_id: null,
    conseiller_nom: null,
    etape: "r1",
    date_prochain_rdv: "2026-08-21",
    heure_prochain_rdv: null,
    potentiel: totaux({ montant_pu: 220000, montant_ps: 40000 }),
    opportunite_id: "o1",
    statut_opportunite: "en_cours",
    date_relance: null,
    profil: { objectifs: [] },
    photo_url: null,
    rdv_manque: false,
    issue_perte: null,
    commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z",
    updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

describe("StepSummary", () => {
  it("affiche les trois emplacements, y compris à zéro", () => {
    render(<StepSummary totaux={totaux({ montant_pu: 220000 })} />);
    expect(screen.getByText("PU")).toBeInTheDocument();
    expect(screen.getByText("220 k€")).toBeInTheDocument();
    // PP et PS à zéro restent affichés : l'alignement d'une colonne à
    // l'autre est ce qui rend la comparaison possible.
    expect(screen.getByText("PP")).toBeInTheDocument();
    expect(screen.getByText("PS")).toBeInTheDocument();
    expect(screen.getAllByText("0 €")).toHaveLength(2);
  });

  // La ligne "Pr." (prime annuelle
  // HT) n'était pas lisible dans l'entête de colonne, elle n'apparaît plus.
  it("n'affiche pas la prime annuelle, même non nulle", () => {
    render(<StepSummary totaux={totaux({ prime_annuelle_ht: 9000 })} />);
    expect(screen.queryByText("Pr.")).not.toBeInTheDocument();
  });
});

describe("ProspectCard, potentiel", () => {
  /* La taille du dossier se lit carte repliée, en pastille ; le détail
     reste au dépliage. Elle n'additionne pas la PP au capital. */
  it("repliée : la taille du dossier, sans le détail", () => {
    renderAvecQuery(<ProspectCard prospect={prospect()} etape="r1" />);
    expect(screen.getByText("Vincent PETIT")).toBeInTheDocument();
    // La PU seule : 220K€, pas 220K€ + 40K€ de PS.
    expect(screen.getByTestId("taille-dossier")).toHaveTextContent("220 k€");
    expect(screen.queryByText("PU")).not.toBeInTheDocument();
  });

  it("dépliée : le détail sous la pastille", () => {
    renderAvecQuery(<ProspectCard prospect={prospect()} etape="r1" />);
    fireEvent.click(screen.getByText("Vincent PETIT"));
    // 220K€ deux fois : la pastille (PU seule) et la ligne PU du détail.
    expect(screen.getAllByText("220 k€")).toHaveLength(2);
    expect(screen.getByText("40 k€")).toBeInTheDocument();
    expect(screen.getByTestId("taille-dossier")).toHaveTextContent("220 k€");
  });

  // Plus de prime annuelle dans le pipe, le
  // détail se limite à PU / PP / PS.
  it("dépliée : la prime annuelle (Pr.) ne s'affiche plus, même non nulle", () => {
    renderAvecQuery(
      <ProspectCard
        prospect={prospect({ potentiel: totaux({ montant_pu: 220000, prime_annuelle_ht: 9000 }) })}
        etape="r1"
      />,
    );
    fireEvent.click(screen.getByText("Vincent PETIT"));
    expect(screen.getAllByText("220 k€")).toHaveLength(2);
    expect(screen.queryByText(/Pr\./)).not.toBeInTheDocument();
  });

  // L'heure suit la date sur la carte quand elle existe.
  it("repliée : la date du rendez-vous porte l'heure quand elle existe", () => {
    renderAvecQuery(
      <ProspectCard
        prospect={prospect({ heure_prochain_rdv: "14:30:00" })}
        etape="r1"
      />,
    );
    // JJ/MM/AAAA, année toujours comprise ; ni « RDV » ni « à », l'heure
    // suit la date.
    expect(screen.getByTestId("date-rdv")).toHaveTextContent(/^21\/08\/2026 14h30$/);
  });
});
