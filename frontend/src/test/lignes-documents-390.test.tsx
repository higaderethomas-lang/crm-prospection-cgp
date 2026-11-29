/**
 * À 390 px, LE NOM D'UN DOCUMENT RESTE LISIBLE.
 *
 * Les lignes DER, Bilan patrimonial, LCB-FT client et celles des contrats
 * signés étaient des rangées `flex` sans retour à la ligne, le nom en
 * `flex-1` (base nulle) : le badge et les boutons gardaient leur largeur, le
 * nom se tassait à zéro, et « Télécharger » sortait de l'écran (mesuré à
 * `right=409` pour 390). La règle : la rangée passe à la ligne, et sous
 * `sm` le nom prend sa ligne entière, les gestes passent dessous.
 *
 * jsdom ne calcule aucune mise en page : ce test tient les CLASSES qui la
 * font. La mesure elle-même se refait au navigateur, à 390 px.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { DocumentReglementaireCard } from "@/components/crm/DocumentReglementaireCard";
import { RubriqueCliquable } from "@/components/commun/RubriqueCliquable";
import * as apiReglementaire from "@/lib/api-reglementaire";
import { SANS_SIGNATURE } from "./fixtures";

function rendre(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const DER_SIGNE = {
  id: "d1", personne_id: "p1", affaire_id: null, type: "der" as const,
  contenu_html: "<p>DER</p>", statut: "signe" as const,
  genere_le: "2026-10-19T09:00:00Z", finalise_le: "2026-10-19T10:00:00Z",
  signe_le: "2026-10-19", ...SANS_SIGNATURE,
};

/** La rangée flex la plus proche qui contient le nom. */
function rangeeDe(element: HTMLElement): HTMLElement {
  let courant: HTMLElement | null = element.parentElement;
  while (courant && !courant.className.includes("justify-between")) {
    courant = courant.parentElement;
  }
  if (!courant) throw new Error("rangée introuvable");
  return courant;
}

describe("lignes de documents à 390 px", () => {
  it("la ligne d'un document fabriqué dans son atelier passe à la ligne, le nom en entier", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [DER_SIGNE],
    });
    rendre(
      <DocumentReglementaireCard
        personneId="p1" type="der" titre="Document d'entrée en relation"
        ouvrirAilleurs={() => {}}
      />,
    );
    const nom = await screen.findByText("Document d'entrée en relation");
    const cible = nom.closest("button") as HTMLElement;
    expect(cible.className).toMatch(/\bbasis-full\b/);
    expect(cible.className).toMatch(/\bsm:basis-0\b/);
    expect(rangeeDe(cible).className).toMatch(/\bflex-wrap\b/);
  });

  it("la ligne de consultation d'un contrat signé aussi", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [{ ...DER_SIGNE, type: "rapport_adequation" as const }],
    });
    rendre(
      <DocumentReglementaireCard
        personneId="p1" type="rapport_adequation" titre="Rapport d'adéquation" lecture
      />,
    );
    const nom = await screen.findByText("Rapport d'adéquation");
    const conteneur = nom.parentElement as HTMLElement;
    expect(conteneur.className).toMatch(/\bbasis-full\b/);
    expect(rangeeDe(conteneur).className).toMatch(/\bflex-wrap\b/);
  });

  it("toute rubrique cliquable passe à la ligne plutôt que de déborder", () => {
    render(
      <RubriqueCliquable onOuvrir={() => {}} libelleOuvrir="Ouvrir">
        <span>Questionnaire de profil de risque</span>
        <button type="button">Télécharger</button>
      </RubriqueCliquable>,
    );
    const rangee = screen.getByText("Questionnaire de profil de risque").parentElement as HTMLElement;
    expect(rangee.className).toMatch(/\bflex-wrap\b/);
  });
});
