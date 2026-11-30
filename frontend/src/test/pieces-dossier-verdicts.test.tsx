/**
 * Verdicts de conformité sur la fiche.
 *
 * Une carte d'identité périmée ou un justificatif au nom de quelqu'un
 * d'autre ne doit pas passer sans un mot à l'écran. Ces tests verrouillent
 * le fait qu'il le dise.
 *
 * Rien n'est mesuré en pixels ici (jsdom n'a aucun moteur de mise en page,
 * avertissement de vitest.config) : on teste ce qui s'affiche et ce qui ne
 * s'affiche pas.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { PiecesDossierSection } from "@/components/crm/PiecesDossierSection";
import * as apiBaseClient from "@/lib/api-base-client";
import * as apiLienDepot from "@/lib/api-lien-depot";
import type { Piece, VerdictPiece } from "@/lib/api-base-client";

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function verdict(surcharges: Partial<VerdictPiece> = {}): VerdictPiece {
  return {
    code: "cni_expiree",
    gravite: "bloquant",
    texte_cgp: "Pièce d'identité expirée depuis le 14/02/2024.",
    texte_client:
      "Votre pièce d'identité a expiré le 14/02/2024 : déposez une pièce en cours de validité.",
    champ: "date_expiration",
    calcule_le: "2026-08-17T09:12:04Z",
    ...surcharges,
  };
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
    analyse_le: "2026-08-17T09:12:04Z",
    verdicts: [],
    ...surcharges,
  };
}

async function servir(...elements: Piece[]) {
  vi.spyOn(apiBaseClient, "listerPieces").mockResolvedValue({ elements });
  renderAvecQuery(<PiecesDossierSection personneId="p1" />);
  /* Le dossier est REPLIÉ à l'ouverture (il faut cliquer pour déposer).
     Ces tests portent sur son contenu : ils l'ouvrent, du geste du
     conseiller. */
  const entete = await screen.findByRole(
    "button", { name: /Pièces du dossier client/ },
  );
  if (entete.getAttribute("aria-expanded") === "false") fireEvent.click(entete);
}

beforeEach(() => {
  vi.restoreAllMocks();
  // La section porte aussi le bandeau des champs extraits d'une pièce.
  // Ces tests ne jugent que les verdicts : aucune proposition, le
  // bandeau reste absent.
  vi.spyOn(apiLienDepot, "listerPropositionsPieces").mockResolvedValue({ elements: [] });
  vi.spyOn(apiBaseClient, "listerTypesPieceDepot").mockResolvedValue({
    elements: [
      { id: "piece_identite", libelle: "Pièce d'identité", libelle_client: "Votre pièce d'identité", requis: true },
    ],
  });
});

describe("Verdicts sur une pièce", () => {
  it("affiche le texte du conseiller, sa pastille et sa date", async () => {
    await servir(piece({ verdicts: [verdict()] }));

    expect(
      await screen.findByText(/Pièce d'identité expirée depuis le 14\/02\/2024/),
    ).toBeInTheDocument();
    expect(screen.getByText("Bloquant")).toBeInTheDocument();
    expect(screen.getByText("17/08/2026")).toBeInTheDocument();
  });

  it("n'affiche JAMAIS le texte adressé au client sur l'écran du conseiller", async () => {
    await servir(piece({ verdicts: [verdict()] }));
    await screen.findByText(/expirée depuis/);

    // Deux destinataires, deux textes : la phrase à la deuxième
    // personne part dans le mail de relance, pas sur la fiche.
    expect(screen.queryByText(/Votre pièce d'identité a expiré/)).not.toBeInTheDocument();
    expect(screen.queryByText(/déposez une pièce/)).not.toBeInTheDocument();
  });

  it("distingue les trois gravités", async () => {
    await servir(
      piece({
        verdicts: [
          verdict(),
          verdict({
            code: "identite_divergente",
            gravite: "avertissement",
            texte_cgp: "Prénom sur la pièce : « JULES » ; sur la fiche : « Julien ».",
            texte_client: null,
            champ: "prenom",
          }),
          verdict({
            code: "cni_expire_bientot",
            gravite: "information",
            texte_cgp: "Pièce d'identité valable jusqu'au 01/02/2027 (moins de 6 mois).",
            texte_client: null,
          }),
        ],
      }),
    );

    expect(await screen.findByText("Bloquant")).toBeInTheDocument();
    expect(screen.getByText("À vérifier")).toBeInTheDocument();
    expect(screen.getByText("Info")).toBeInTheDocument();
  });

  it("porte le code de la règle en infobulle : c'est lui l'identité, pas le texte", async () => {
    await servir(piece({ verdicts: [verdict()] }));
    expect(await screen.findByTitle("cni_expiree")).toBeInTheDocument();
  });

  it("affiche deux divergences du même code sans les écraser l'une l'autre", async () => {
    await servir(
      piece({
        verdicts: [
          verdict({
            code: "identite_divergente",
            gravite: "avertissement",
            texte_cgp: "Nom sur la pièce : « ROUX » ; sur la fiche : « Mercier ».",
            texte_client: null,
            champ: "nom",
          }),
          verdict({
            code: "identite_divergente",
            gravite: "avertissement",
            texte_cgp: "Date de naissance sur la pièce : 14/02/1988 ; sur la fiche : 14/02/1987.",
            texte_client: null,
            champ: "date_naissance",
          }),
        ],
      }),
    );

    expect(await screen.findByText(/« ROUX »/)).toBeInTheDocument();
    expect(screen.getByText(/14\/02\/1988/)).toBeInTheDocument();
  });
});

describe("Pièce jamais contrôlée contre pièce sans verdict", () => {
  it("une pièce contrôlée et propre annonce une DÉTECTION, pas un quitus", async () => {
    await servir(piece({ verdicts: [] }));
    expect(
      await screen.findByText(/Contrôlée le 17\/08\/2026 : aucune anomalie détectée/),
    ).toBeInTheDocument();
  });

  /* CE QUE LA PHRASE COUVRE, ET C'EST MOINS QU'ON NE CROIRAIT.
     Verdicts vide sur une pièce analysée veut dire une seule chose : les
     règles qui EXISTENT pour ce document se sont tues. Ce n'est pas tout le
     document qui a été vérifié. Le référentiel compte 23 types de
     pièces et la lecture n'en reconnaît que DEUX (identité, justificatif de
     domicile) : sur un RIB ou un avis d'imposition, les seuls contrôles qui
     tournent sont le type déclaré contre le type lu et le nom porté contre
     la fiche. Rien sur le contenu. « Rien à signaler » se lirait comme un
     quitus réglementaire sur une pièce dont presque rien n'a été regardé ;
     « aucune anomalie détectée » dit ce qui s'est passé - une détection a
     tourné, elle n'a rien levé - sans rien promettre du reste.

     La phrase ne doit pas non plus empiéter sur le cas voisin, déjà tenu par
     le verdict `controle_sans_conclusion` (« ce document ne s'est pas laissé
     lire, rien n'y a été vérifié ») : celui-là dit qu'AUCUNE détection n'a pu
     tourner, celui-ci qu'elles ont tourné sans rien lever. */
  it("ne promet jamais qu'il n'y a « rien à signaler »", async () => {
    await servir(piece({ verdicts: [] }));
    await screen.findByText(/aucune anomalie détectée/);
    expect(screen.queryByText(/rien à signaler/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/conforme/i)).not.toBeInTheDocument();
  });

  it("tient en une phrase : aucun sous-titre qui explique le contrôle", async () => {
    // Pas de métacommentaire à l'écran : la ligne dit la date et l'issue,
    // elle n'énumère pas ce qui a été regardé.
    await servir(piece({ verdicts: [] }));
    const ligne = await screen.findByText(/aucune anomalie détectée/);
    expect(ligne.textContent).toBe("Contrôlée le 17/08/2026 : aucune anomalie détectée.");
  });

  it("une pièce JAMAIS contrôlée ne dit rien, surtout pas qu'elle est propre", async () => {
    // Le défaut que ce contrôle corrige : une photo de CNI n'est pas lue en
    // local. Écrire « conforme » dessus serait pire que de se taire.
    await servir(piece({ analyse_le: null, verdicts: [] }));
    await screen.findByText(/cni\.pdf/);
    expect(screen.queryByText(/anomalie/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Contrôlée le/)).not.toBeInTheDocument();
  });

  it("une réponse d'un back antérieur au socle ne casse pas l'affichage", async () => {
    const ancienne = piece();
    delete ancienne.verdicts;
    delete ancienne.analyse_le;
    await servir(ancienne);

    const ligne = (await screen.findByText(/cni\.pdf/)).closest("div")!;
    expect(within(ligne).getByText("Pièce d'identité")).toBeInTheDocument();
    expect(screen.queryByText(/anomalie/)).not.toBeInTheDocument();
  });
});

describe("Bandeau de tête", () => {
  it("compte les pièces à revoir, au pluriel", async () => {
    await servir(
      piece({ id: "p1", nom_fichier: "cni.pdf", verdicts: [verdict()] }),
      piece({
        id: "p2",
        nom_fichier: "edf.pdf",
        verdicts: [verdict({ code: "justificatif_trop_vieux" })],
      }),
    );
    expect(await screen.findByText(/2 pièces à revoir/)).toBeInTheDocument();
  });

  it("cliquer le bandeau amène la première pièce à revoir", async () => {
    const amene = vi.fn();
    Element.prototype.scrollIntoView = amene;
    await servir(
      piece({ id: "p1", nom_fichier: "cni.pdf", verdicts: [] }),
      piece({ id: "p2", nom_fichier: "edf.pdf", verdicts: [verdict()] }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "1 pièce à revoir" }));
    expect(amene).toHaveBeenCalledTimes(1);
    expect(amene.mock.instances[0]).toHaveAttribute("data-piece", "p2");
  });

  it("au singulier quand il n'y en a qu'une", async () => {
    await servir(
      piece({ id: "p1", nom_fichier: "cni.pdf", verdicts: [verdict()] }),
      piece({ id: "p2", nom_fichier: "edf.pdf", verdicts: [] }),
    );
    expect(await screen.findByText(/1 pièce à revoir/)).toBeInTheDocument();
  });

  it("compte les PIÈCES, pas les verdicts", async () => {
    await servir(
      piece({
        verdicts: [verdict(), verdict({ code: "piece_tiers", champ: "nom" })],
      }),
    );
    expect(await screen.findByText(/1 pièce à revoir/)).toBeInTheDocument();
  });

  it("se tait quand seuls des avertissements sortent : le dossier reste recevable", async () => {
    await servir(
      piece({
        verdicts: [
          verdict({
            code: "adresse_divergente",
            gravite: "avertissement",
            texte_cgp: "Code postal du justificatif : 75011 ; sur la fiche : 69002.",
            texte_client: null,
            champ: "code_postal",
          }),
        ],
      }),
    );
    await screen.findByText(/Code postal du justificatif/);
    expect(screen.queryByText(/à revoir/)).not.toBeInTheDocument();
  });

  it("se tait sur un dossier propre", async () => {
    await servir(piece({ verdicts: [] }));
    await screen.findByText(/aucune anomalie détectée/);
    expect(screen.queryByText(/à revoir/)).not.toBeInTheDocument();
  });
});

// Le bouton d'analyse : une pièce déposée avant les contrôles, ou déposée
// par le CGP, se relit à la demande.
describe("bouton d'analyse d'une pièce", () => {
  it("relance la lecture et annonce les propositions à trancher", async () => {
    const analyser = vi
      .spyOn(apiLienDepot, "analyserPiece")
      .mockResolvedValue({ elements: [{ id: "p1" }, { id: "p2" }] as never });
    await servir(piece({ nom_fichier: "cni.pdf", analyse_le: null }));

    fireEvent.click(await screen.findByTitle("Analyser cni.pdf"));

    await waitFor(() => expect(analyser).toHaveBeenCalledWith("piece1"));
  });

  it("pièce déjà contrôlée : le bouton propose de la relire", async () => {
    await servir(piece({ nom_fichier: "cni.pdf", analyse_le: "2026-08-17T09:00:00Z" }));
    expect(await screen.findByTitle("Relire cni.pdf")).toBeInTheDocument();
  });
});
