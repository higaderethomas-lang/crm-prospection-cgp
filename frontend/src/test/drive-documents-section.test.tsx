/**
 * Le drive de la fiche client : les copies de toutes les signatures se
 * rangent dans un même dossier, pour tout montrer depuis un seul endroit en
 * cas de contrôle.
 *
 * Ce que le drive doit prouver ici : il RASSEMBLE, il ne stocke rien. Deux
 * magasins (les pièces, les documents générés) remontent dans les dossiers
 * du drive : les pièces du client et sa réglementation. Pas de dossier
 * « Réglementation produit ». Chaque ligne se télécharge par sa propre
 * route. Un brouillon n'y entre pas : il n'a pas de PDF, il n'y a rien à
 * montrer au contrôleur.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { DriveDocumentsSection } from "@/components/crm/DriveDocumentsSection";
import * as apiBaseClient from "@/lib/api-base-client";
import * as apiDepot from "@/lib/api-lien-depot";
import * as apiReglementaire from "@/lib/api-reglementaire";
import type { Piece } from "@/lib/api-base-client";
import type { DocumentGenere } from "@/lib/api-reglementaire";
import { SANS_SIGNATURE } from "./fixtures";

function piece(surcharge: Partial<Piece> = {}): Piece {
  return {
    id: "pi1",
    type: "justificatif_domicile",
    nom_fichier: "attestation-edf.pdf",
    libelle_affiche: "Justificatif de domicile",
    taille_octets: 12_000,
    mime: "application/pdf",
    televerse_le: "2026-06-01T09:00:00Z",
    televerse_par_nom: "Julien MERCIER",
    ...surcharge,
  };
}

function document(surcharge: Partial<DocumentGenere> = {}): DocumentGenere {
  return {
    id: "do1",
    personne_id: "p1",
    type: "der",
    contenu_html: "<p>Entrée en relation</p>",
    statut: "signe",
    genere_le: "2026-07-01T09:00:00Z",
    finalise_le: "2026-07-01T10:00:00Z",
    signe_le: "2026-07-02",
    ...SANS_SIGNATURE,
    ...surcharge,
  };
}

function renderDrive() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DriveDocumentsSection personneId="p1" />
    </QueryClientProvider>,
  );
}

/* L'écran rendu, PUIS ses deux dossiers ouverts - du geste que fait le
   conseiller. Ils sont repliés à l'ouverture (on clique pour déposer), et
   ces tests-ci portent tous
   sur leur CONTENU. Celui qui vérifie le repli lui-même n'appelle pas ce
   helper. */
async function renderDriveOuvert() {
  renderDrive();
  for (const titre of [
    "Pièces du dossier client", "Réglementation client",
  ]) {
    const entete = await screen.findByRole("button", { name: new RegExp(titre) });
    if (entete.getAttribute("aria-expanded") === "false") fireEvent.click(entete);
  }
}

/* Un dossier se trouve par son en-tête (le bouton de repli) et se lit dans
   la `section` qui l'entoure : c'est là que ses lignes vivent.

   IL EST REPLIÉ À L'OUVERTURE de l'écran (on clique pour déposer). Ces
   tests portent sur son
   CONTENU : ils l'ouvrent donc, du même geste que le conseiller. Le test du
   repli lui-même, lui, ne clique pas. */
function dossier(titre: string): HTMLElement {
  const entete = screen.getByRole("button", { name: new RegExp(titre) });
  if (entete.getAttribute("aria-expanded") === "false") fireEvent.click(entete);
  return entete.closest("section") as HTMLElement;
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] } as never);
  vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({ elements: [] });
  // Le dossier des pièces porte le compteur des propositions.
  vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({ elements: [] });
  // Et son référentiel de types, lu sur l'API.
  vi.spyOn(apiBaseClient, "listerTypesPieceDepot").mockResolvedValue({ elements: [] });
});

describe("DriveDocumentsSection", () => {
  it("les deux dossiers sont REPLIÉS à l'ouverture", async () => {
    /** Les dossiers du drive sont repliés par défaut, et on clique pour
     *  déposer.
     *
     *  L'inverse, au motif de l'inspection, coûterait des listes dépliées
     *  d'un coup et un dépôt de fichier offert
     *  en permanence sur un écran qu'on ouvre surtout pour LIRE. Le compte
     *  reste sur l'onglet replié : rien n'est caché, on sait ce qu'il y a
     *  dedans sans l'ouvrir. */
    renderDrive();

    for (const titre of [
      "Pièces du dossier client", "Réglementation client",
    ]) {
      const entete = await screen.findByRole("button", { name: new RegExp(titre) });
      expect(entete).toHaveAttribute("aria-expanded", "false");
    }
    // Et le dépôt n'est pas offert tant qu'on n'a pas ouvert.
    expect(screen.queryByRole("button", { name: /Déposer/ })).toBeNull();
  });

  it("les deux dossiers sont là même vides : la structure ne dépend pas du contenu", async () => {
    await renderDriveOuvert();

    expect(await screen.findByRole("button", { name: /Pièces du dossier client/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Réglementation client/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Réglementation produit/ })).toBeNull();
  });

  it("range chaque dossier du plus récent au plus ancien", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        document({ signe_le: "2026-07-02" }),
        document({ id: "do2", type: "questionnaire_esg", signe_le: "2026-07-10" }),
      ],
    });

    await renderDriveOuvert();

    const recent = await screen.findByText("Questionnaire : préférences de durabilité");
    const ancien = screen.getByText("DER");
    expect(
      recent.compareDocumentPosition(ancien) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("une fiche de suivi annuel n'entre pas dans le drive, même finalisée", async () => {
    /** Sans gabarit CNCEF le document naît
     *  vide, il reste invisible partout tant que le gabarit n'existe pas.
     * Les documents déjà en base ne s'affichent pas. */
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        document({ id: "do12", type: "suivi_annuel" }),
      ],
    });

    await renderDriveOuvert();

    await screen.findByRole("button", { name: /Réglementation client/ });
    expect(screen.queryByText("Fiche de suivi annuel")).not.toBeInTheDocument();
  });

  it("un brouillon n'entre pas dans le drive : il n'a pas de PDF à montrer", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        document({ id: "do9", statut: "brouillon", finalise_le: null, signe_le: null }),
      ],
    });

    await renderDriveOuvert();

    await screen.findByRole("button", { name: /Réglementation client/ });
    expect(within(dossier("Réglementation client")).getByText("Aucun document.")).toBeInTheDocument();
    expect(screen.queryByText("DER")).not.toBeInTheDocument();
  });

  it("chaque ligne passe par la route de son magasin", async () => {
    const ouvrirPiece = vi.spyOn(apiBaseClient, "ouvrirPiece").mockResolvedValue();
    // « Télécharger » télécharge : pas d'onglet, le
    // contrôleur reste sur le Drive du client.
    const ouvrirPdf = vi
      .spyOn(apiReglementaire, "telechargerPdfDocument")
      .mockResolvedValue();
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [piece()],
    } as never);
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [document()],
    });

    await renderDriveOuvert();

    fireEvent.click(await screen.findByRole("button", { name: /Télécharger/ }));
    await waitFor(() => expect(ouvrirPdf).toHaveBeenCalledWith("do1"));
    fireEvent.click(await screen.findByTitle("Ouvrir attestation-edf.pdf"));
    await waitFor(() =>
      expect(ouvrirPiece).toHaveBeenCalledWith(
        expect.objectContaining({ id: "pi1" }),
      ),
    );
  });

  it("le dossier des pièces garde le dépôt : déménagé, pas amputé", async () => {
    await renderDriveOuvert();

    // Le dépôt par le CGP vivait dans l'onglet Dossier réglementaire ; sans
    // lui ici, seul le portail client permettrait encore d'ajouter une pièce.
    expect(await screen.findByRole("button", { name: /Déposer/ })).toBeInTheDocument();
    expect(screen.getByLabelText("Déposer un fichier")).toBeInTheDocument();
  });

  it("dit d'où vient chaque document : dans un dossier, un questionnaire et un document réglementaire se lisent", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        document(),
        document({ id: "do2", type: "kyc", signe_le: "2026-07-03" }),
        document({
          id: "do3", type: "rapport_lcb_ft", signe_le: "2026-07-04",
        }),
      ],
    });

    await renderDriveOuvert();

    expect(await screen.findByText("Questionnaire")).toBeInTheDocument();
    /* Le badge dit la FAMILLE, la ligne dit le NOM : le
       rapport de conseil se range avec les documents réglementaires, il
       ne forme plus une famille à lui seul. Deux documents réglementaires
       ici, donc deux badges. */
    expect(screen.getAllByText("Document réglementaire")).toHaveLength(2);
  });

  it("un dossier se replie et se déplie, ouvert par défaut", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [document()],
    });

    await renderDriveOuvert();

    await screen.findByText("DER");
    const entete = screen.getByRole("button", { name: /Réglementation client/ });
    // Ouvert d'entrée : le contrôleur voit tout sans cliquer.
    expect(entete.getAttribute("aria-expanded")).toBe("true");

    fireEvent.click(entete);
    expect(entete.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("DER")).not.toBeInTheDocument();

    fireEvent.click(entete);
    expect(await screen.findByText("DER")).toBeInTheDocument();
  });
});
