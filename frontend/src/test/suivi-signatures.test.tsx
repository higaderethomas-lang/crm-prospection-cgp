/**
 * Écran « Suivi des signatures » : en cours ou signées récemment, conformité
 * client seule, « Relancer » quand le serveur dit `a_relancer` (5 jours sans
 * réponse), par l'enveloppe qui porte le document. L'entrée du menu et le
 * retour depuis la fiche y ramènent.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { LigneSuiviSignature } from "@/lib/api-suivi-signatures";

const lire = vi.fn();
const relancer = vi.fn();
vi.mock("@/lib/api-suivi-signatures", () => ({
  lireSuiviSignatures: (v: unknown) => lire(v),
  relancerSignature: (id: unknown) => relancer(id),
}));
// Le rail lit l'identité pour filtrer ses entrées : hors sujet.
vi.mock("@/hooks/useMoi", () => ({ useMoi: () => ({ data: undefined }) }));

import SuiviSignatures from "@/pages/SuiviSignatures";
import { AppSidebar } from "@/components/AppSidebar";
import { SidebarProvider } from "@/components/ui/sidebar";
import { origineFiche } from "@/lib/chemins";

function ligne(s: Partial<LigneSuiviSignature> = {}): LigneSuiviSignature {
  return {
    document_id: "d1", type: "der", libelle: "Document d'entrée en relation (DER)",
    personne: { id: "p1", nom: "Charpentier", prenom: "Hélène", statut: "prospect", nature: "physique" },
    conseiller_nom: "Claire MARTIN", enveloppe_id: "e1",
    envoyee_le: "2026-11-12T09:00:00Z", signe_le: null,
    date_limite: null, en_retard: false, nb_signataires: 2, nb_signes: 1,
    derniere_relance_le: null, jours_sans_reponse: 8, a_relancer: true, ...s,
  };
}

function afficher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><SuiviSignatures /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  lire.mockReset().mockImplementation((vue: string) => Promise.resolve(vue === "en_cours"
    ? {
      elements: [
        ligne(),
        ligne({
          document_id: "d2", type: "rapport_lcb_ft", libelle: "Contrôle LCB-FT client",
          enveloppe_id: "e2",
          personne: { id: "p2", nom: "Garnier Rénovation SARL", prenom: null, statut: "prospect", nature: "morale" },
          jours_sans_reponse: 2, a_relancer: false,
          date_limite: "2026-11-20", en_retard: true,
        }),
      ],
      total: 2, nb_a_relancer: 1,
    }
    : {
      elements: [ligne({
        document_id: "d3", enveloppe_id: null, signe_le: "2026-11-18",
        a_relancer: false, jours_sans_reponse: null, nb_signes: 2,
      })],
      total: 1, nb_a_relancer: 0,
    }));
  relancer.mockReset().mockResolvedValue({ destinataire: "helene.charpentier@exemple.fr" });
});

describe("Suivi des signatures", () => {
  it("en cours : envoyée le, client, document, et Relancer quand le serveur le dit", async () => {
    afficher();
    const lignes = await screen.findAllByTestId("ligne-signature");
    expect(lignes).toHaveLength(2);
    const [helene, societe] = lignes;
    expect(within(helene).getByText("Hélène CHARPENTIER")).toBeInTheDocument();
    expect(within(helene).getByText("Document d'entrée en relation (DER)")).toBeInTheDocument();
    expect(within(helene).getByText("il y a 8 jours")).toBeInTheDocument();
    expect(within(helene).getByText("1/2")).toBeInTheDocument();
    expect(within(helene).getByRole("button", { name: /^Relancer Hélène CHARPENTIER/ })).toBeInTheDocument();
    // Plus de famille produit : la conformité client seule.
    expect(screen.queryByText("Conformité produit")).toBeNull();
    // La fiche s'ouvre sur sa conformité client, et son retour ramène ici.
    const lien = within(helene).getByRole("link", { name: "Hélène CHARPENTIER" }).getAttribute("href");
    expect(lien).toBe("/prospect/p1/fiche?retour=signatures#conformite-client");
    // Une société s'ouvre sur sa fiche société.
    expect(within(societe).getByRole("link").getAttribute("href")).toBe(
      "/societe/p2/fiche?retour=signatures#conformite-client",
    );
    expect(within(societe).getByText("Échéance dépassée le 20/11/2026")).toBeInTheDocument();
    expect(within(societe).queryByRole("button", { name: /^Relancer/ })).toBeNull();
    expect(within(societe).getByText("En attente")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "En cours de signature (2)" })).toBeInTheDocument();
    expect(screen.getByText(/1 à relancer/)).toBeInTheDocument();
  });

  it("Relancer relance l'enveloppe du document et le dit", async () => {
    afficher();
    const [helene] = await screen.findAllByTestId("ligne-signature");
    fireEvent.click(within(helene).getByRole("button", { name: /^Relancer/ }));
    await waitFor(() => expect(relancer).toHaveBeenCalledWith("e1"));
    expect(
      await screen.findByText("Relance envoyée à helene.charpentier@exemple.fr pour Hélène CHARPENTIER."),
    ).toBeInTheDocument();
  });

  it("signées récemment : la date de signature, sans bouton", async () => {
    afficher();
    await screen.findAllByTestId("ligne-signature");
    const onglet = screen.getByRole("tab", { name: "Signées récemment" });
    fireEvent.mouseDown(onglet);
    fireEvent.click(onglet);
    await waitFor(() => expect(lire).toHaveBeenCalledWith("signees"));
    expect(await screen.findByRole("columnheader", { name: "Signé le" })).toBeInTheDocument();
    const panneau = screen.getByRole("tabpanel");
    const [signee] = await within(panneau).findAllByTestId("ligne-signature");
    expect(within(signee).getByText("18/11/2026")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Relancer/ })).toBeNull();
  });
});

describe("Accès au Suivi des signatures", () => {
  it("le rail porte l'entrée, lien vers /suivi-signatures", () => {
    render(
      <MemoryRouter>
        <SidebarProvider defaultOpen>
          <AppSidebar />
        </SidebarProvider>
      </MemoryRouter>,
    );
    const lien = screen.getByRole("link", { name: "Suivi des signatures" });
    expect(lien.getAttribute("href")).toBe("/suivi-signatures");
  });

  it("le retour d'une fiche ouverte depuis le suivi y ramène", () => {
    expect(origineFiche("signatures")).toEqual({
      chemin: "/suivi-signatures", libelle: "au suivi des signatures",
    });
  });
});
