import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/api-parcours", () => ({
  parcoursDeVente: vi.fn(async () => ({ etape: "r1", statut: "prospect", date_prochain_rdv: "2026-12-01" })),
}));

import { BadgesPilotageCgp, DetailCompletude, libelleParcours } from "@/components/crm/BadgesPilotageCgp";
import { completudeBilan, type FaitsBilan } from "@/lib/completude-bilan";
import { parcoursDeVente } from "@/lib/api-parcours";

afterEach(cleanup);

const FAITS_VIDES: FaitsBilan = {
  personne: {}, adresse: {}, situationMatrimoniale: "",
  nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0, nbSocietes: 0,
  tmi: "",
  impotRevenu: "", capaciteEpargne: false, nbObjectifs: 0, blocsSansObjet: [],
};

const monter = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <BadgesPilotageCgp personneId="p1" />
    </QueryClientProvider>,
  );

/** Les sources de l'application, hors tests. */
const sources = (dossier: string): string[] => readdirSync(dossier, { withFileTypes: true }).flatMap((entree) => {
  const chemin = join(dossier, entree.name);
  if (entree.isDirectory()) return entree.name === "test" ? [] : sources(chemin);
  return /\.(ts|tsx)$/.test(entree.name) ? [chemin] : [];
});

describe("les badges du CGP", () => {
  it("dit l'étape du parcours et le prochain rendez-vous", async () => {
    monter();
    expect(await screen.findByTestId("badge-parcours")).toHaveTextContent("R1");
    expect(screen.getByTestId("badge-parcours")).toHaveTextContent("RDV");
  });

  it("un lead n'a pas d'étape, le badge ne dit que son rendez-vous", async () => {
    vi.mocked(parcoursDeVente).mockResolvedValueOnce({ etape: null, statut: "lead", date_prochain_rdv: "2026-12-01" });
    monter();
    const badge = await screen.findByTestId("badge-parcours");
    expect(badge).toHaveTextContent(/^RDV/);
    expect(badge).not.toHaveTextContent("Prospect");
  });

  /* La complétude ne s'affiche plus que dans le menu de gauche. */
  it("l'en-tête ne porte plus l'indicateur « Bilan 97 »", async () => {
    monter();
    expect(await screen.findByTestId("badge-parcours")).toBeInTheDocument();
    expect(screen.queryByTestId("badge-completude")).toBeNull();
    expect(screen.queryByTestId("indicateur-circulaire")).toBeNull();
    expect(screen.queryByText("Bilan")).toBeNull();
  });

  /* Plus de mode confidentiel, nulle part. */
  it("plus de bouton « Mode confidentiel » à côté du nom", async () => {
    monter();
    expect(await screen.findByTestId("badge-parcours")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByText(/confidentiel/i)).toBeNull();
  });

  it("aucune source de l'application ne porte encore le mode confidentiel", () => {
    const racine = resolve(__dirname, "..");
    // L'état, ses lectures, ses props et ses textes à l'écran ; les commentaires qui datent le retrait restent permis.
    const trace = /setConfidentiel|!confidentiel\b|confidentiel\s*[?&]|confidentiel=\{|\{confidentiel\}|>\s*Mode confidentiel|"[^"\n]*mode confidentiel/i;
    const fautifs = sources(racine).filter((chemin) => trace.test(readFileSync(chemin, "utf8")));
    expect(fautifs.map((chemin) => chemin.slice(racine.length + 1))).toEqual([]);
  });

  /* Le statut et l'étape sont deux informations distinctes. */
  it("nomme l'étape, jamais le statut d'un prospect : R0, R1", () => {
    expect(libelleParcours("r_moins_1", "prospect")).toBe("R-1");
    expect(libelleParcours(null, "prospect")).toBe("Hors pipe");
    expect(libelleParcours(null, "lead")).toBe("Lead");
    expect(libelleParcours("r0", "prospect")).toBe("R0");
    expect(libelleParcours("r_sign", "client")).toBe("Client");
  });

  /* Une petite note au survol dit à quoi sert chaque badge. */
  it("le badge de parcours dit qu'il est réservé au conseiller", async () => {
    monter();
    fireEvent.focus(await screen.findByTestId("badge-parcours"));
    expect(await screen.findByRole("tooltip")).toHaveTextContent(/conseiller seulement/);
  });
});

describe("indicateur circulaire de complétude", () => {
  it("passe au vert à 100 % et reste doré en dessous", async () => {
    const { IndicateurCirculaire } = await import("@/components/crm/BadgesPilotageCgp");
    const { render: rendre, screen: ecran } = await import("@testing-library/react");
    const { unmount } = rendre(<IndicateurCirculaire pct={84} />);
    expect(ecran.getByTestId("indicateur-circulaire")).toHaveAttribute("data-complet", "non");
    expect(ecran.getByText("84")).toBeInTheDocument();
    unmount();
    rendre(<IndicateurCirculaire pct={100} />);
    expect(ecran.getByTestId("indicateur-circulaire")).toHaveAttribute("data-complet", "oui");
    expect(ecran.getByText("100")).toBeInTheDocument();
  });

  it("trois chiffres tiennent dans l'anneau de 28 px", async () => {
    const { IndicateurCirculaire } = await import("@/components/crm/BadgesPilotageCgp");
    const { render: rendre, screen: ecran } = await import("@testing-library/react");
    const { unmount } = rendre(<IndicateurCirculaire pct={100} />);
    expect(ecran.getByText("100").className).toContain("text-[0.5625rem]");
    unmount();
    rendre(<IndicateurCirculaire pct={84} />);
    expect(ecran.getByText("84").className).toContain("text-[0.6875rem]");
  });

  it("borne l'arc entre 0 et 100", async () => {
    const { IndicateurCirculaire } = await import("@/components/crm/BadgesPilotageCgp");
    const { render: rendre, screen: ecran } = await import("@testing-library/react");
    rendre(<IndicateurCirculaire pct={140} />);
    expect(ecran.getByText("100")).toBeInTheDocument();
  });
});

describe("le détail de la complétude, partagé avec le menu de gauche", () => {
  it("dit le pourcentage de chaque rubrique et ce qui manque", () => {
    const faits: FaitsBilan = {
      ...FAITS_VIDES,
      personne: { civilite: "M.", nom: "Dumont", prenom: "Raoul", dateNaissance: "1949-08-08", lieuNaissance: "New York",
        telephone: "0600000000", email: "r@x.fr", statutPro: "Salarié", profession: "Gérant" },
      adresse: { adresse: "1 rue", codePostal: "75001", ville: "Paris" }, situationMatrimoniale: "Marié(e)",
      // Marié, le régime matrimonial compte.
      regimeMatrimonial: "Communauté réduite aux acquêts",
    };
    render(<DetailCompletude completude={completudeBilan(faits)} />);
    expect(screen.getByText("État civil").nextSibling).toHaveTextContent("100 %");
    expect(screen.getByText("Fiscalité").nextSibling).toHaveTextContent("0 %");
    expect(screen.getByText(/Fiscalité : TMI/)).toBeInTheDocument();
    expect(screen.queryByText(/État civil : /)).not.toBeInTheDocument();
  });
});
