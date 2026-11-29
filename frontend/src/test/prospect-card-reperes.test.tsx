/**
 * Carte du kanban : la taille du dossier en pastille, repliée comme
 * dépliée, et les initiales du conseiller. La pastille sur la ligne du rendez-vous,
 * les initiales à côté du nom, le nom en 13 px sur toute la largeur.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { ProspectCard } from "@/components/crm/ProspectCard";
import type { Prospect } from "@/lib/api-types";

function renderCarte(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function prospect(pu: number, pp: number, ps: number): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Marchand", prenom: "Henri",
    telephone: null, email: null,
    conseiller_id: "c1", conseiller_nom: "Hélène GARNIER",
    etape: "r1", date_prochain_rdv: "2026-11-06", heure_prochain_rdv: null,
    potentiel: { montant_pu: pu, montant_pp_annualise: pp, montant_ps: ps, prime_annuelle_ht: 0 },
    opportunite_id: "o1", statut_opportunite: "en_cours", date_relance: null,
    profil: { objectifs: [] }, photo_url: null,
    rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
  };
}

const CONSEILLER = { initiales: "HG", nom: "Hélène GARNIER", teinte: "statut-pastille-green" };

describe("ProspectCard, taille du dossier", () => {
  it("carte repliée : la PU seule en pastille, au palier du dossier", () => {
    renderCarte(<ProspectCard prospect={prospect(120_000, 6_000, 180_000)} etape="r1" />);
    const pastille = screen.getByTestId("taille-dossier");
    expect(pastille).toHaveTextContent("120 k€");
    expect(pastille).toHaveAttribute("data-palier", "moyen");
    // Gamme verte : les jetons `--palier-*`, ni gris ni blanc.
    expect(pastille).toHaveClass("palier-moyen");
  });

  it("aucune pastille sans business saisi", () => {
    renderCarte(<ProspectCard prospect={prospect(0, 0, 0)} etape="r1" />);
    expect(screen.queryByTestId("taille-dossier")).toBeNull();
  });
});

describe("ProspectCard, conseiller", () => {
  it("ses initiales à côté du nom, son nom au survol et pour le lecteur d'écran", () => {
    renderCarte(<ProspectCard prospect={prospect(0, 0, 0)} etape="r1" conseiller={CONSEILLER} />);
    const repere = screen.getByTitle("Hélène GARNIER");
    expect(repere).toHaveTextContent("HG");
    expect(repere).toHaveClass("statut-pastille-green");
    expect(screen.getByText("Conseiller : Hélène GARNIER")).toHaveClass("sr-only");
  });

  it("sans conseiller connu, aucun repère", () => {
    renderCarte(<ProspectCard prospect={prospect(0, 0, 0)} etape="r1" />);
    expect(screen.queryByText(/Conseiller :/)).toBeNull();
  });
});

describe("ProspectCard : le nom a la ligne, la pastille descend", () => {
  const avecRdv = (): Prospect => ({ ...prospect(160_000, 0, 0), heure_prochain_rdv: "13:30:00" });

  it("le nom partage sa ligne avec les initiales et le chevron, plus avec la pastille", () => {
    renderCarte(<ProspectCard prospect={avecRdv()} etape="r1" conseiller={CONSEILLER} />);
    const ligneDuNom = screen.getByTestId("nom-carte").parentElement!;
    expect(ligneDuNom).toContainElement(screen.getByTitle("Hélène GARNIER"));
    expect(ligneDuNom).toContainElement(screen.getByRole("button", { name: /Détail de/ }));
    expect(ligneDuNom).not.toContainElement(screen.getByTestId("taille-dossier"));
  });

  it("la pastille est sur la ligne du rendez-vous, à droite de la date", () => {
    renderCarte(<ProspectCard prospect={avecRdv()} etape="r1" conseiller={CONSEILLER} />);
    const date = screen.getByTestId("date-rdv");
    const pastille = screen.getByTestId("taille-dossier");
    const ligne = pastille.parentElement!;
    expect(ligne).toContainElement(date);
    expect(date.compareDocumentPosition(pastille) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    /* Avec « RDV manqué », les marqueurs se replient dans le groupe
       de la date, la pastille ne part pas seule sur une troisième ligne. */
    const groupe = ligne.firstElementChild!;
    expect(groupe).toContainElement(date);
    expect(groupe).toHaveClass("min-w-min", "flex-1", "basis-0", "flex-wrap");
  });

  it("le lecteur d'écran et la touche Tab rencontrent le nom avant les initiales et le chevron", () => {
    const { container } = renderCarte(
      <MemoryRouter>
        <ProspectCard prospect={avecRdv()} etape="r1" conseiller={CONSEILLER} lienFiche="/client/p1/fiche" />
      </MemoryRouter>,
    );
    const lien = screen.getByRole("link", { name: "Henri MARCHAND" });
    const pastille = screen.getByTitle("Hélène GARNIER");
    const chevron = screen.getByRole("button", { name: /Détail de/ });
    expect(lien.compareDocumentPosition(pastille) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(lien.compareDocumentPosition(chevron) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    /* La copie qui réserve la place à droite du nom est muette et invisible. */
    const copie = container.querySelector("[data-reserve-place]")!;
    expect(copie).toHaveAttribute("aria-hidden", "true");
    expect(copie).toHaveClass("invisible");
    expect(copie.querySelector("button, [title]")).toBeNull();
  });

  it("l'heure garde la couleur de la date (contraste 4,5:1, pas d'opacité)", () => {
    renderCarte(<ProspectCard prospect={avecRdv()} etape="r1" />);
    expect(screen.getByTestId("date-rdv").innerHTML).not.toMatch(/opacity/);
  });

  it("le nom en 13 px, coupé entre deux mots seulement (« LOCATIO / N »)", () => {
    renderCarte(<ProspectCard prospect={avecRdv()} etape="r1" />);
    const nom = screen.getByTestId("nom-carte");
    expect(nom).toHaveClass("text-[13px]", "break-words");
    expect(nom.className).not.toMatch(/overflow-wrap:anywhere|\btext-sm\b/);
  });

  it("la date sans « RDV » ni « à », sur une ligne ; le lecteur d'écran garde le mot", () => {
    renderCarte(<ProspectCard prospect={avecRdv()} etape="r1" />);
    const date = screen.getByTestId("date-rdv");
    expect(date).toHaveTextContent(/^06\/11\/2026 13h30$/);
    expect(date.closest(".whitespace-nowrap")).not.toBeNull();
    expect(screen.getByText("Rendez-vous le")).toHaveClass("sr-only");
  });
});
