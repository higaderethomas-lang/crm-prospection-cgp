/**
 * Pièces du dossier client, sur le patron de
 * rendez-vous-section.test.tsx : mêmes helpers, mêmes vi.spyOn sur le module
 * d'API.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { PiecesDossierSection } from "@/components/crm/PiecesDossierSection";
import { FournisseurPresentation } from "@/components/commun/ModePresentation";
import * as apiBaseClient from "@/lib/api-base-client";
import { ApiError } from "@/lib/api";
import * as apiDepot from "@/lib/api-lien-depot";
import type { Piece } from "@/lib/api-base-client";
import type { PropositionPiece } from "@/lib/api-lien-depot";

const toastErreur = vi.fn();
const toastSucces = vi.fn();

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

/* Le dossier « Pièces du dossier client » est REPLIÉ à l'ouverture (il faut
   cliquer pour déposer). Ces tests
   portent sur son contenu et sur le dépôt : ils l'ouvrent d'abord, du geste
   du conseiller. */
async function ouvrirLeDossier() {
  const entete = await screen.findByRole(
    "button", { name: /Pièces du dossier client/ },
  );
  if (entete.getAttribute("aria-expanded") === "false") fireEvent.click(entete);
}

function piece(surcharges: Partial<Piece> = {}): Piece {
  return {
    id: "piece1",
    type: "piece_identite",
    nom_fichier: "cni.pdf",
    taille_octets: 182933,
    mime: "application/pdf",
    televerse_le: "2026-08-12T10:00:00Z",
    televerse_par_nom: "Marie Durand",
    ...surcharges,
  };
}

function proposition(surcharges: Partial<PropositionPiece> = {}): PropositionPiece {
  return {
    id: "prop1",
    piece_id: "piece1",
    nom_fichier: "cni.pdf",
    champ: "date_naissance",
    champ_cible: true,
    valeur: "1894-05-08",
    statut: "proposee",
    cree_le: "2026-08-17T09:00:00Z",
    traite_le: null,
    ...surcharges,
  };
}

/** Extrait du référentiel servi par `GET /referentiel/pieces-depot`, dans
 *  l'ordre du serveur (pas alphabétique : l'écran trie). */
const TYPES_SERVIS: apiBaseClient.TypePieceDepot[] = [
  { id: "piece_identite", libelle: "Pièce d'identité", libelle_client: "Votre pièce d'identité", requis: true },
  { id: "justificatif_domicile", libelle: "Justificatif de domicile", libelle_client: "Un justificatif de domicile", requis: true },
  { id: "rib", libelle: "RIB", libelle_client: "Votre RIB", requis: false },
  { id: "releve_assurance_vie", libelle: "Relevé d'assurance-vie", libelle_client: "Vos relevés d'assurance-vie", requis: false },
];

beforeEach(() => {
  vi.restoreAllMocks();
  toastErreur.mockClear();
  toastSucces.mockClear();
  // La section porte le compteur des propositions à trancher.
  // Sans propositions, elle rend exactement ce qu'elle rendait avant.
  vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({ elements: [] });
  // Le référentiel des pièces est servi par l'API : plus
  // de copie front.
  vi.spyOn(apiBaseClient, "listerTypesPieceDepot").mockResolvedValue({ elements: TYPES_SERVIS });
});

describe("PiecesDossierSection", () => {
  it("affiche une pièce avec son type lisible, son nom et sa date", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    // Le sélecteur de dépôt affiche aussi "Pièce d'identité" (valeur par
    // défaut) : la vérification du type de la ligne se scope à la ligne
    // elle-même, sur son nom de fichier, pour ne pas confondre les deux.
    const ligne = (await screen.findByText(/cni\.pdf/)).closest("div")!;
    expect(within(ligne).getByText("Pièce d'identité")).toBeInTheDocument();
    expect(within(ligne).getByText(/12\/08\/2026/)).toBeInTheDocument();
  });

  it("titre une pièce par son nom métier, le fichier restant en second", async () => {
    // Le serveur écrit le nom métier, la ligne le porte en titre.
    // Le nom du fichier d'origine reste lisible juste dessous : rien ne se
    // perd, le CGP retrouve ce que le client a envoyé.
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [
        piece({
          type: "autre",
          type_piece: "justificatif_domicile",
          libelle_affiche: "Justificatif de domicile",
          nom_fichier: "attestation de domicile edf.pdf",
        }),
      ],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    const ligne = (await screen.findByText(/attestation de domicile edf\.pdf/)).closest(
      "div",
    )!;
    expect(within(ligne).getByText("Justificatif de domicile")).toBeInTheDocument();
    expect(
      within(ligne).getByText(/attestation de domicile edf\.pdf/),
    ).toBeInTheDocument();
  });

  it("sans nom métier du serveur, la ligne retombe sur le type du catalogue", async () => {
    // Réponse d'un back antérieur au nom métier : l'écran ne se vide pas.
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [piece({ type: "rib", nom_fichier: "scan01.pdf" })],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    const ligne = (await screen.findByText(/scan01\.pdf/)).closest("div")!;
    expect(within(ligne).getByText("RIB")).toBeInTheDocument();
  });

  it("une pièce sans type ne répète pas son nom de fichier", async () => {
    // Le serveur retombe sur `nom_fichier` : l'afficher en titre
    // ET en second rang ferait une ligne qui bégaie.
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [
        piece({
          type: "autre",
          libelle_affiche: "carte ID.pdf",
          nom_fichier: "carte ID.pdf",
        }),
      ],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    expect(await screen.findAllByText("carte ID.pdf")).toHaveLength(1);
  });

  it("aucune pièce : le bloc propose d'en déposer une", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    expect(await screen.findByText(/Aucune pièce/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Déposer/ })).toBeInTheDocument();
  });

  it("le téléversement appelle l'API avec le type choisi et le fichier", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    const televerser = vi
      .spyOn(apiBaseClient, "televerserPiece")
      .mockResolvedValue(piece());

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);

    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    // Change explicitement le type par défaut ("À détecter") pour "RIB" :
    // sans cette étape, le test reste vert même si le composant envoyait
    // toujours le type par défaut au lieu du type choisi.
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "RIB" }));

    const fichier = new File(["contenu"], "rib.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [fichier] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));

    /* Le type FIN part avec le fichier. Il ne
       partait pas, et la pièce s'affichait « Sans type » juste après le
       dépôt alors que le conseiller venait de le choisir. */
    await waitFor(() =>
      expect(televerser).toHaveBeenCalledWith("p1", "rib", fichier, "rib"),
    );
  });

  it("un dépôt périme aussi la fiche d'un autre membre, celle que montre l'écran du foyer", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    vi.spyOn(apiBaseClient, "televerserPiece").mockResolvedValue(piece());
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    // L'écran du foyer montre la fiche du porteur (p2), le dépôt est sur p1.
    client.setQueryData(["fiche-patrimoniale", "p2"], { donnees: {} });
    render(<QueryClientProvider client={client}><PiecesDossierSection personneId="p1" /></QueryClientProvider>);

    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);
    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [new File(["contenu"], "cni.pdf", { type: "application/pdf" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));

    await waitFor(() =>
      expect(client.getQueryState(["fiche-patrimoniale", "p2"])?.isInvalidated).toBe(true),
    );
  });

  it("sans type choisi, le dépôt laisse la lecture classer la pièce", async () => {
    /* Le défaut du sélecteur était « Pièce d'identité » : un avis déposé
       sans y toucher partait déclaré carte d'identité, et le dossier
       gagnait un écart de type que personne n'avait commis. « À détecter »
       n'envoie aucun type fin, et le serveur nomme la pièce à la lecture. */
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    const televerser = vi
      .spyOn(apiBaseClient, "televerserPiece")
      .mockResolvedValue(piece());

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    const fichier = new File(["contenu"], "scan.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [fichier] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));

    await waitFor(() =>
      expect(televerser).toHaveBeenCalledWith("p1", "autre", fichier, undefined),
    );
  });

  it("la suppression demande confirmation, puis appelle l'API", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    const supprimer = vi.spyOn(apiBaseClient, "supprimerPiece").mockResolvedValue(undefined);

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);

    await ouvrirLeDossier();
    /* Le NOM DU FICHIER et non le type : « Pièce d'identité » s'écrit aussi
       dans les deux sélecteurs de type de ce bloc, et cette attente ne
       tenait que parce qu'elle courait avant leur rendu. */
    await screen.findByText(/cni\.pdf/);

    /* LA CORBEILLE DIT « RETIRER » : son infobulle
       disait « Supprimer » alors que la modale qu'elle ouvre dit « Retirer »,
       pour un geste qui n'efface rien (ligne conservée en base, fichier
       conservé au stockage). Deux verbes pour un geste, et le faux des deux
       était celui de l'infobulle. */
    fireEvent.click(screen.getByRole("button", { name: /^Retirer .* du dossier$/ }));
    expect(supprimer).not.toHaveBeenCalled();

    fireEvent.click(await screen.findByRole("button", { name: /^Retirer$/ }));
    await waitFor(() => expect(supprimer).toHaveBeenCalledWith("piece1"));
  });

  it("la confirmation dit ce que le retrait fait vraiment : ce n'est pas un effacement", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);

    await ouvrirLeDossier();
    /* Le NOM DU FICHIER et non le type : « Pièce d'identité » s'écrit aussi
       dans les deux sélecteurs de type de ce bloc, et cette attente ne
       tenait que parce qu'elle courait avant leur rendu. */
    await screen.findByText(/cni\.pdf/);
    fireEvent.click(screen.getByRole("button", { name: /^Retirer .* du dossier$/ }));

    const dialogue = await screen.findByRole("alertdialog");
    // Le texte precedent promettait "le fichier reste conserve en base" :
    // faux des deux cotes (c'est la ligne qui reste en base, le fichier reste
    // au stockage). Un CGP qui retire le RIB d'un client ayant demande
    // l'effacement croyait faire un geste RGPD.
    // Phrase réduite au minimum : la nuance RGPD reste,
    // en trois mots.
    expect(dialogue).toHaveTextContent(/disparaît du dossier, sans être effacé\./);
    expect(dialogue).not.toHaveTextContent(/fichier reste conservé en base/);
  });

  it("une erreur d'API affiche un message et ne vide pas la liste", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    vi.spyOn(apiBaseClient, "supprimerPiece").mockRejectedValue(
      new ApiError(500, "erreur_http", "Erreur serveur."),
    );

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);

    await ouvrirLeDossier();
    /* Le NOM DU FICHIER et non le type : « Pièce d'identité » s'écrit aussi
       dans les deux sélecteurs de type de ce bloc, et cette attente ne
       tenait que parce qu'elle courait avant leur rendu. */
    await screen.findByText(/cni\.pdf/);

    fireEvent.click(screen.getByRole("button", { name: /^Retirer .* du dossier$/ }));
    fireEvent.click(await screen.findByRole("button", { name: /^Retirer$/ }));

    /* SUR LA LIGNE DE LA PIÈCE : le refus partait en `toast.error`, qui est
       muet. */
    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(screen.getByText(/cni\.pdf/)).toBeInTheDocument();
  });

  // Format unifié du périmètre (lib/erreurs) : un 422 se détaille
  // champ par champ. L'ancienne variante locale enveloppait le détail dans
  // le message du serveur ; elle a disparu à l'unification.
  it("une erreur 422 affiche le détail champ par champ du format unifié", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    vi.spyOn(apiBaseClient, "televerserPiece").mockRejectedValue(
      new ApiError(422, "champs_invalides", "Type de fichier non accepté.", {
        mime: "text/plain",
      }),
    );

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);

    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    const fichier = new File(["contenu"], "notes.txt", { type: "text/plain" });
    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [fichier] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));

    /* Sous la zone de dépôt : LA PHRASE DU SERVEUR, puis le détail par champ.
       Ce test exigeait « mime : text/plain » SEUL auparavant, et
       pinnait donc un défaut : `messageErreur` jetait `e.message` sur tout 422,
       y compris quand c'est lui qui porte l'information. Le conseiller lisait
       « mime : text/plain » pour un fichier au mauvais format, et
       « taille_octets : 31457289 » pour un fichier trop lourd. La phrase ne se
       jette plus que sur le 422 générique de Pydantic, où elle ne dit rien. */
    /* « (mime : text/plain) » est un mot
       technique (le message générique ne l'adjoint plus non plus). LA MÊME PHRASE QUE LE PORTAIL CLIENT, qui dit ce qu'il faut
       envoyer à la place. */
    expect(
      await screen.findByText(
        "Ce type de fichier n'est pas accepté : envoyez un PDF ou une photo (JPEG ou PNG).",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/mime/)).toBeNull();
  });

  it("le refus d'un dépôt s'efface au geste suivant", async () => {
    /* Le message restait affiché après le dépôt réussi d'un PDF
       juste après, et se lisait comme un échec du second. */
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    vi.spyOn(apiBaseClient, "televerserPiece")
      .mockRejectedValueOnce(
        new ApiError(422, "champs_invalides", "Type de fichier non accepté.", {
          mime: "text/plain",
        }),
      )
      .mockResolvedValueOnce(piece());

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [new File(["x"], "notes.txt", { type: "text/plain" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));
    await screen.findByText(/n'est pas accepté/);

    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [new File(["x"], "rib.pdf", { type: "application/pdf" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));
    await waitFor(() => expect(screen.queryByText(/n'est pas accepté/)).toBeNull());
  });

  it("un dépôt réussi efface le refus du dépôt précédent", async () => {
    /* « Le fichier est vide. » restait sous
       la liste après le dépôt réussi du fichier suivant. */
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    const televerser = vi
      .spyOn(apiBaseClient, "televerserPiece")
      .mockRejectedValueOnce(new ApiError(422, "champs_invalides", "Le fichier est vide."))
      .mockResolvedValueOnce(piece());

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    const deposer = (nom: string) => {
      fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
        target: { files: [new File(["x"], nom, { type: "application/pdf" })] },
      });
      fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));
    };
    deposer("vide.pdf");
    expect(await screen.findByText("Le fichier est vide.")).toBeInTheDocument();

    deposer("vrai.pdf");
    await waitFor(() => expect(televerser).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.queryByText("Le fichier est vide.")).not.toBeInTheDocument(),
    );
  });

  /* Pièces arrivées par le portail de dépôt : elles portent leur
     origine et leur type du référentiel des 22 pièces. Les dépôts CGP
     (type choisi, téléverseur nommé) ne changent pas d'un pixel. */
  it("une pièce déposée par le client affiche son origine et son type du référentiel", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [
        piece({
          nom_fichier: "releve-av.pdf",
          type: "autre",
          type_piece: "releve_assurance_vie",
          deposee_par_client: true,
          televerse_par_nom: null,
        }),
      ],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    const ligne = (await screen.findByText(/releve-av\.pdf/)).closest("div")!;
    expect(within(ligne).getByText("Relevé d'assurance-vie")).toBeInTheDocument();
    expect(within(ligne).getByText(/déposée par le client/)).toBeInTheDocument();
  });

  it("une pièce client sans type précisé retombe sur le type du catalogue, avec son origine", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [
        piece({
          type: "autre",
          type_piece: null,
          deposee_par_client: true,
          televerse_par_nom: null,
        }),
      ],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    const ligne = (await screen.findByText(/cni\.pdf/)).closest("div")!;
    expect(within(ligne).getByText("Autre")).toBeInTheDocument();
    expect(within(ligne).getByText(/déposée par le client/)).toBeInTheDocument();
  });

  it("une pièce déposée par le CGP ne change pas : type du catalogue, téléverseur, pas d'origine client", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({
      elements: [piece({ deposee_par_client: false })],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    const ligne = (await screen.findByText(/cni\.pdf/)).closest("div")!;
    expect(within(ligne).getByText("Pièce d'identité")).toBeInTheDocument();
    expect(within(ligne).getByText(/Marie Durand/)).toBeInTheDocument();
    expect(within(ligne).queryByText(/déposée par le client/)).not.toBeInTheDocument();
  });

  it("refuse localement un fichier de plus de 10 Mo, sans appeler l'API", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    const televerser = vi.spyOn(apiBaseClient, "televerserPiece");

    renderAvecQuery(<PiecesDossierSection personneId="p1" />);

    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    const enorme = new File([new Uint8Array(11 * 1024 * 1024)], "gros.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(screen.getByLabelText("Déposer un fichier"), {
      target: { files: [enorme] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Déposer/ }));

    expect(
      await screen.findByText("Fichier trop volumineux : 10 Mo maximum."),
    ).toBeInTheDocument();
    expect(televerser).not.toHaveBeenCalled();
  });
});

/* La section des pièces dit ce qu'il reste à
   trancher et emmène le CGP là où ça se tranche (la section du bilan), le
   seul endroit où les propositions s'affichent. */
describe("PiecesDossierSection : compteur des propositions à trancher", () => {
  it("compte les propositions en attente et ancre vers leur section", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [
        proposition(),
        proposition({ id: "prop2", champ: "ville", valeur: "Lyon" }),
        // Déjà tranchée : elle ne compte plus.
        proposition({ id: "prop3", champ: "prenom", statut: "acceptee" }),
      ],
    });
    const aller = vi.fn();
    renderAvecQuery(
      <PiecesDossierSection personneId="p1" allerALaSection={aller} />,
    );

    expect(await screen.findByText("2 propositions à trancher")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "État civil" }));

    expect(aller).toHaveBeenCalledWith("etat-civil");
  });

  /* Le Drive se montre en « Présentation client » ; les propositions de la
     lecture des pièces sont un arbitrage interne. */
  it("en « Présentation client » : pas de compteur des propositions", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    const propositions = vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition(), proposition({ id: "prop2", champ: "ville", valeur: "Lyon" })],
    });
    renderAvecQuery(
      <FournisseurPresentation actif><PiecesDossierSection personneId="p1" allerALaSection={vi.fn()} /></FournisseurPresentation>,
    );
    await screen.findByRole("button", { name: /Pièces du dossier client/ });
    await waitFor(() => expect(propositions).not.toHaveBeenCalled());
    expect(screen.queryByText(/propositions? à trancher/)).toBeNull();
  });

  it("une seule proposition : le compteur reste au singulier", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition()],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    expect(await screen.findByText("1 proposition à trancher")).toBeInTheDocument();
  });

  it("aucune proposition en attente : aucun compteur", async () => {
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [piece()] });
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition({ statut: "refusee" })],
    });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();

    await screen.findByText(/cni\.pdf/);
    expect(screen.queryByText(/à trancher/)).not.toBeInTheDocument();
  });
});

describe("PiecesDossierSection : types de pièce", () => {
  it("le sélecteur de dépôt propose les types servis par l'API, triés", async () => {
    /* La liste venait d'une copie front du référentiel, qui avait déjà
       divergé une fois (le RIB, ajouté au back, absent ici dix jours). Un type ajouté au serveur doit apparaître sans toucher au
       front. */
    vi.spyOn(apiBaseClient, "listerTypesPieceDepot").mockResolvedValue({
      elements: [
        ...TYPES_SERVIS,
        { id: "attestation_neuve", libelle: "Attestation ajoutée au serveur", libelle_client: "", requis: false },
      ],
    });
    vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements: [] });
    renderAvecQuery(<PiecesDossierSection personneId="p1" />);
    await ouvrirLeDossier();
    await screen.findByText(/Aucune pièce/);

    fireEvent.keyDown(screen.getByRole("combobox"), { key: "ArrowDown" });
    const options = (await screen.findAllByRole("option")).map((o) => o.textContent);
    expect(options).toEqual([
      "À détecter",
      "Attestation ajoutée au serveur",
      "Justificatif de domicile",
      "Pièce d'identité",
      "Relevé d'assurance-vie",
      "RIB",
    ]);
  });
});
