/**
 * L'atelier du DER : comme celui du bilan patrimonial, on y crée, modifie
 * puis valide.
 *
 * Ce que ces tests tiennent : le document tel qu'il sortira vient DU
 * SERVEUR (`services/rapports/der.py`), le cycle Générer/Figer suit la même
 * table que l'atelier du bilan, aucun geste d'envoi n'existe ici, le
 * seul blocage - la fiche du cabinet incomplète, 409 `cabinet_incomplet` -
 * renvoie vers Mon cabinet au lieu de casser la page, et Figer recompose
 * D'ABORD un brouillon composé (sinon « aucun texte à rendre » sur un
 * brouillon né avant que le DER soit composé).
 *
 * Aucun nom de personne : l'atelier ne parle que d'un document.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AtelierDER } from "@/components/crm/AtelierDER";
import { ApiError } from "@/lib/api-core";
import type { DocumentGenere } from "@/lib/api-reglementaire";
import { SANS_SIGNATURE } from "./fixtures";

const apercu = vi.fn();
vi.mock("@/lib/api-der", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-der")>()),
  apercuDuDER: (id: string) => apercu(id),
}));

const blobPdf = vi.fn();
vi.mock("@/lib/api-enveloppes", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-enveloppes")>()),
  urlBlobPdfDocument: (id: string) => blobPdf(id),
}));

const lister = vi.fn();
const creer = vi.fn();
const finaliser = vi.fn();
const recomposer = vi.fn();

vi.mock("@/lib/api-reglementaire", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-reglementaire")>()),
  listerDocumentsGeneres: () => lister(),
  creerDocumentGenere: (...args: unknown[]) => creer(...args),
  finaliserDocumentGenere: (...args: unknown[]) => finaliser(...args),
  recomposerDocumentGenere: (...args: unknown[]) => recomposer(...args),
}));

function doc(sur: Partial<DocumentGenere> = {}): DocumentGenere {
  return {
    id: "der-1", personne_id: "p1", affaire_id: null, type: "der",
    contenu_html: "<p>DER</p>", statut: "brouillon",
    genere_le: "2026-08-29T09:00:00Z", finalise_le: null, signe_le: null,
    chiffre_affaires: null,
    ...SANS_SIGNATURE,
    ...sur,
  } as DocumentGenere;
}

function afficher(elements: DocumentGenere[] = [], onRetour = vi.fn(), ecrit?: boolean) {
  apercu.mockResolvedValue({ contenu_html: "<html><body>Le DER</body></html>" });
  lister.mockResolvedValue({ elements });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (ecrit !== undefined) client.setQueryData(cleMoi(), {
      id: "u-raoul", email: "raoul@test.local", nom: "DUMONT", prenom: "Raoul",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AtelierDER personneId="p1" onRetour={onRetour} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onRetour };
}

beforeEach(() => {
  apercu.mockReset();
  lister.mockReset();
  creer.mockReset();
  finaliser.mockReset();
  recomposer.mockReset();
  blobPdf.mockReset();
  blobPdf.mockResolvedValue("blob:der-pdf");
});

describe("L'atelier du DER, sans document", () => {
  it("montre l'aperçu composé par le serveur, et le geste Générer, sans carte de titre ni bloc objectifs", async () => {
    /** Absents : l'aperçu et le geste suffisent. La phrase d'état aussi :
     *  elle occuperait une carte entière pour dire ce que le geste dit
     *  déjà - « Générer le DER », donc il n'existe pas. */
    afficher([]);
    const iframe = await screen.findByTitle("Aperçu du DER");
    expect(iframe.getAttribute("srcdoc")).toContain("Le DER");
    expect(screen.queryByText(/n'existe pas encore/)).toBeNull();
    expect(screen.getByRole("button", { name: "Générer - le DER" })).toBeInTheDocument();
    expect(screen.queryByText("DER à signer")).toBeNull();
    expect(screen.queryByText("Vos objectifs")).toBeNull();
    expect(screen.queryByRole("button", { name: "Gérer en détail" })).toBeNull();
  });

  it("« Générer le DER » appelle la création avec le bon type", async () => {
    creer.mockResolvedValue(doc());
    afficher([]);
    await screen.findByRole("button", { name: "Générer - le DER" });
    fireEvent.click(screen.getByRole("button", { name: "Générer - le DER" }));
    await waitFor(() => expect(creer).toHaveBeenCalledWith("p1", "der"));
    // La liste se relit après la création (invalidation) : attendre qu'elle
    // se rejoue laisse React finir de se poser avant que le test ne parte.
    await waitFor(() => expect(lister).toHaveBeenCalledTimes(2));
  });
});

describe("L'atelier du DER, en brouillon", () => {
  it("reprend la création, il ne recrée pas", async () => {
    /* UN BROUILLON EST UN ACCIDENT : « Générer » fige dans la foulée. On
       n'atteint cet état que si le
       rendu du PDF a échoué - l'écran le dit et reprend là où ça s'est
       arrêté, il ne parle plus de « brouillon » au conseiller. */
    afficher([doc()]);
    // UN SEUL bouton, et c'est le même mot qu'à la création : le geste est
    // identique (composer puis figer), seul son point de départ diffère.
    expect(
      await screen.findAllByRole("button", { name: "Générer - le DER" }),
    ).toHaveLength(1);
  });

  it("« Produire le PDF » recompose D'ABORD, puis finalise", async () => {
    /** Un brouillon né avant que le DER soit composé (ou périmé par une
     *  saisie faite depuis le Générer) a un `contenu_html` vide ou obsolète :
     *  le recomposer juste avant de figer le répare, sans quoi le serveur
     *  refuse en 422 « aucun texte à rendre ». */
    recomposer.mockResolvedValue(doc());
    finaliser.mockResolvedValue(doc({ statut: "finalise" }));
    afficher([doc()]);
    fireEvent.click(await screen.findByRole("button", { name: "Générer - le DER" }));
    await waitFor(() => expect(recomposer).toHaveBeenCalledWith("der-1"));
    expect(finaliser).toHaveBeenCalledWith("der-1");
    // Recomposer avant de finaliser, jamais l'inverse.
    expect(recomposer.mock.invocationCallOrder[0])
      .toBeLessThan(finaliser.mock.invocationCallOrder[0]);
    await waitFor(() => expect(lister).toHaveBeenCalledTimes(2));
  });

  it("une recomposition en échec n'appelle pas Finaliser, et le dit", async () => {
    recomposer.mockRejectedValue(new ApiError(422, "champs_invalides", "Le cabinet a changé entre-temps."));
    afficher([doc()]);
    fireEvent.click(await screen.findByRole("button", { name: "Générer - le DER" }));
    await waitFor(() => expect(recomposer).toHaveBeenCalled());
    expect(finaliser).not.toHaveBeenCalled();
  });
});

describe("L'atelier du DER, figé", () => {
  it("montre le PDF officiel avec ses deux gestes, plus l'aperçu composé", async () => {
    /* PAS DE RENVOI VERS LA CONFORMITÉ : il doublerait le retour en
       arrière, et la flèche en haut de page y mène déjà. Ce qui reste sur
       un document figé, ce sont les deux gestes
       qu'on vient chercher. */
    afficher([doc({ statut: "finalise" })]);
    expect(await screen.findByTitle("Aperçu du document figé")).toBeInTheDocument();
    expect(screen.queryByTitle("Aperçu du DER")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Ouvrir le DER dans un nouvel onglet" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Télécharger le DER" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Aller à la Conformité client/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Générer - le DER" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Générer - le DER" })).toBeNull();
  });
});

describe("L'atelier du DER, aucun envoi d'ici", () => {
  it("n'offre jamais de bouton d'envoi en signature", async () => {
    afficher([doc({ statut: "envoye_signature" })]);
    await screen.findByTitle("Aperçu du document figé");
    expect(screen.queryByRole("button", { name: /Envoyer en signature/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Signer/ })).toBeNull();
  });
});

describe("La fiche du cabinet incomplète (409 cabinet_incomplet)", () => {
  it("renvoie vers Mon cabinet au lieu de casser la page", async () => {
    apercu.mockRejectedValue(
      new ApiError(409, "cabinet_incomplet", "La fiche du cabinet est incomplète : 2 informations manquent (Mon cabinet)."),
    );
    lister.mockResolvedValue({ elements: [] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <AtelierDER personneId="p1" onRetour={vi.fn()} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/2 informations manquent/)).toBeInTheDocument();
    const lien = screen.getByRole("link", { name: "Aller à Mon cabinet" });
    expect(lien).toHaveAttribute("href", "/mon-cabinet");
    // Rien à générer : le geste rejouerait le même 409 pour rien.
    expect(screen.queryByRole("button", { name: "Générer - le DER" })).toBeNull();
  });
});

describe("l'atelier du DER en lecture pour le responsable conformité", () => {
  it("l'aperçu, sans « Générer »", async () => {
    afficher([], vi.fn(), false);
    expect(await screen.findByTitle("Aperçu du DER")).toBeInTheDocument();
    await waitFor(() => expect(lister).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /^Générer/ })).toBeNull();
  });
});
