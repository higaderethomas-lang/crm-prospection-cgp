/**
 * Page publique /depot/:jeton (portail de dépôt) : structure
 * et textes (« Bonjour {prénom}, », pièces attendues dans
 * les mots du client, dépôt immédiat au choix des fichiers, résultat par
 * fichier), écran unique du lien mort. Aucune authentification : le module
 * d'API mocké ici est api-depot-public, jamais api-core.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import DepotPieces from "@/pages/DepotPieces";
import * as apiDepot from "@/lib/api-depot-public";
import {
  ErreurDepotApi,
  MESSAGE_LIEN_INVALIDE,
  type VueDepot,
} from "@/lib/api-depot-public";

function vueDepot(surcharges: Partial<VueDepot> = {}): VueDepot {
  return {
    prenom: "Camille",
    pieces_attendues: [
      {
        type: "piece_identite",
        libelle_client: "Votre pièce d'identité en cours de validité (recto-verso)",
      },
      {
        type: "justificatif_domicile",
        libelle_client: "Un justificatif de domicile de moins de 3 mois",
      },
    ],
    pieces_recues: [
      { nom_fichier: "avis.pdf", type_piece: "avis_imposition", deposee_le: "2026-08-13T10:00:00Z" },
    ],
    // L'état du formulaire seul : le questionnaire investisseur a quitté
    // le portail (il se remplit en rendez-vous).
    formulaire: { coordonnees_soumises_le: null },
    ...surcharges,
  };
}

function rendre(jeton = "jeton-x") {
  return render(
    <MemoryRouter initialEntries={[`/depot/${jeton}`]}>
      <Routes>
        <Route path="/depot/:jeton" element={<DepotPieces />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  // Le portail monte aussi le volet « Mes documents », qui lit le
  // drive du client. Aucun test d'ici ne le juge : drive vide.
  vi.spyOn(apiDepot, "lireDriveDepot").mockResolvedValue({ elements: [] });
});

describe("chargement de la vue", () => {
  it("porte le nom de l'application en tête de page", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    rendre();

    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
    expect(screen.getAllByText("CRM Prospection").length).toBeGreaterThan(0);
  });

  it("salue le client par son prénom et liste les pièces attendues et reçues", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    rendre();

    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
    expect(
      screen.getByText(/Votre pièce d'identité en cours de validité/),
    ).toBeInTheDocument();
    expect(screen.getByText(/justificatif de domicile de moins de 3 mois/)).toBeInTheDocument();
    expect(screen.getByText("avis.pdf")).toBeInTheDocument();
    expect(screen.getByText("13/08/2026")).toBeInTheDocument();
  });

  it("une pièce reçue s'annonce par son nom métier, le fichier reste lisible", async () => {
    // Le client a envoyé « attestation de domicile edf.pdf », il
    // relit « Justificatif de domicile ». Le nom du fichier ne disparaît
    // pas : il reste dessous, en second rang.
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(
      vueDepot({
        pieces_recues: [
          {
            nom_fichier: "attestation de domicile edf.pdf",
            libelle_affiche: "Justificatif de domicile",
            type_piece: "justificatif_domicile",
            deposee_le: "2026-08-13T10:00:00Z",
          },
        ],
      }),
    );
    rendre();

    expect(await screen.findByText("Justificatif de domicile")).toBeInTheDocument();
    expect(screen.getByText("attestation de domicile edf.pdf")).toBeInTheDocument();
  });

  it("sans nom métier du serveur, le nom du fichier fait le titre", async () => {
    // Back antérieur au nom métier, ou pièce sans type connu : rien ne se
    // perd, et le nom du fichier ne s'affiche pas deux fois.
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(
      vueDepot({
        pieces_recues: [
          { nom_fichier: "photo.jpg", type_piece: null, deposee_le: "2026-08-13T10:00:00Z" },
        ],
      }),
    );
    rendre();

    expect(await screen.findAllByText("photo.jpg")).toHaveLength(1);
  });

  it("sans prénom : « Bonjour » sans virgule pendante", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot({ prenom: null }));
    rendre();

    expect(await screen.findByText("Bonjour")).toBeInTheDocument();
    expect(screen.queryByText("Bonjour ,")).not.toBeInTheDocument();
  });

  // Format court du jeton : `k7m2-p9x4-t3rb-w6dq`. Le segment
  // porte des tirets, la route ne le coupe ni ne le normalise, et le back
  // doit recevoir EXACTEMENT ce que le client a dans sa barre d'adresse
  // (il résout par empreinte : un caractère de perdu = lien mort).
  it("le jeton court à tirets arrive intact au serveur", async () => {
    const lire = vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    rendre("k7m2-p9x4-t3rb-w6dq");

    await waitFor(() => expect(lire).toHaveBeenCalledWith("k7m2-p9x4-t3rb-w6dq"));
    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
  });

  it("lien mort : le message unique, sans zone de dépôt ni bouton Réessayer", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockRejectedValue(
      new ErreurDepotApi(404, "lien_invalide", MESSAGE_LIEN_INVALIDE),
    );
    rendre("jeton-mort");

    expect(await screen.findByText(MESSAGE_LIEN_INVALIDE)).toBeInTheDocument();
    expect(screen.queryByLabelText("Déposer une pièce")).not.toBeInTheDocument();
    expect(screen.queryByText(/Bonjour/)).not.toBeInTheDocument();
    // Un lien mort ne se retente pas : pas de bouton Réessayer.
    expect(screen.queryByRole("button", { name: /Réessayer/ })).not.toBeInTheDocument();
  });

  // Une panne n'est PAS un lien mort : sinon le client appelle son
  // conseiller, qui régénère et tue le lien déjà parti par mail.
  it("panne de chargement : message de panne et bouton Réessayer qui recharge", async () => {
    const lire = vi
      .spyOn(apiDepot, "lireVueDepot")
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(vueDepot());
    rendre();

    expect(await screen.findByText(apiDepot.MESSAGE_CHARGEMENT)).toBeInTheDocument();
    expect(screen.queryByText(MESSAGE_LIEN_INVALIDE)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Réessayer/ }));

    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
    expect(lire).toHaveBeenCalledTimes(2);
  });
});

describe("zone de dépôt", () => {
  it("input file multiple, PDF/JPEG/PNG, sans prise de photo forcée", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    rendre();

    const input = (await screen.findByLabelText("Déposer une pièce")) as HTMLInputElement;
    expect(input).toHaveAttribute("type", "file");
    expect(input).toHaveAttribute("multiple");
    expect(input).toHaveAttribute("accept", "application/pdf,image/jpeg,image/png");
    expect(input).not.toHaveAttribute("capture");
  });

  it("choisir des fichiers les envoie un par un et affiche le sort de chacun", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    const deposer = vi
      .spyOn(apiDepot, "deposerPieceDepot")
      .mockResolvedValueOnce({ recu: true, deja_presente: false })
      .mockResolvedValueOnce({ recu: true, deja_presente: true });
    rendre();

    const cni = new File(["a"], "cni.pdf", { type: "application/pdf" });
    const photo = new File(["b"], "photo.jpg", { type: "image/jpeg" });
    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [cni, photo] },
    });

    await waitFor(() => expect(deposer).toHaveBeenCalledTimes(2));
    // Sans type choisi : null, jamais une chaîne vide.
    expect(deposer).toHaveBeenNthCalledWith(1, "jeton-x", cni, null);
    expect(deposer).toHaveBeenNthCalledWith(2, "jeton-x", photo, null);

    expect(await screen.findByText(/cni\.pdf : bien reçue/)).toBeInTheDocument();
    expect(screen.getByText(/photo\.jpg : déjà reçue/)).toBeInTheDocument();
  });

  it("la seconde face reçue, le bandeau « une seule face » de la première se tait", async () => {
    const face = {
      code: "cni_face_manquante",
      gravite: "avertissement" as const,
      texte: "Nous n'avons reçu qu'une seule face de votre pièce d'identité.",
    };
    const recue = (nom: string, verdicts: typeof face[]) => ({
      nom_fichier: nom, type_piece: "piece_identite",
      deposee_le: "2026-10-31T05:00:00Z", verdicts,
    });
    vi.spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vueDepot({ pieces_recues: [] }))
      .mockResolvedValueOnce(vueDepot({ pieces_recues: [recue("recto.jpg", [face])] }))
      .mockResolvedValue(vueDepot({
        pieces_recues: [recue("recto.jpg", []), recue("verso.jpg", [])],
      }));
    vi.spyOn(apiDepot, "deposerPieceDepot")
      .mockResolvedValueOnce({ recu: true, deja_presente: false, verdicts: [face] })
      .mockResolvedValueOnce({ recu: true, deja_presente: false, verdicts: [] });
    rendre();

    const champ = await screen.findByLabelText("Déposer une pièce");
    fireEvent.change(champ, { target: { files: [new File(["a"], "recto.jpg", { type: "image/jpeg" })] } });
    expect((await screen.findAllByText(face.texte)).length).toBeGreaterThan(0);

    fireEvent.change(champ, { target: { files: [new File(["b"], "verso.jpg", { type: "image/jpeg" })] } });
    await screen.findByText(/verso\.jpg : bien reçue/);
    await waitFor(() => expect(screen.queryAllByText(face.texte)).toHaveLength(0));
  });

  it("rechargement en échec : le bandeau « une seule face » du dernier envoi reste", async () => {
    const face = {
      code: "cni_face_manquante",
      gravite: "avertissement" as const,
      texte: "Nous n'avons reçu qu'une seule face de votre pièce d'identité.",
    };
    vi.spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vueDepot({ pieces_recues: [] }))
      .mockRejectedValue(new Error("réseau"));
    vi.spyOn(apiDepot, "deposerPieceDepot")
      .mockResolvedValueOnce({ recu: true, deja_presente: false, verdicts: [face] });
    rendre();

    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [new File(["a"], "recto.jpg", { type: "image/jpeg" })] },
    });
    expect(await screen.findByText(face.texte)).toBeInTheDocument();
  });

  it("le drive relit sa liste après un dépôt", async () => {
    /* La pièce déposée rejoignait « Déjà reçues » mais pas le drive, qui ne
       la listait qu'après un F5. */
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    vi.spyOn(apiDepot, "deposerPieceDepot").mockResolvedValue({
      recu: true,
      deja_presente: false,
    });
    const drive = vi
      .spyOn(apiDepot, "lireDriveDepot")
      .mockResolvedValueOnce({ elements: [] })
      .mockResolvedValue({
        elements: [
          { categorie: "piece", id: "p-1", libelle: "qa-photo.png", date: "2026-10-19" },
        ],
      });
    rendre();
    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [new File(["a"], "qa-photo.png", { type: "image/png" })] },
    });
    expect(await screen.findByText("qa-photo.png")).toBeInTheDocument();
    expect(drive).toHaveBeenCalledTimes(2);
  });

  it("le type choisi dans la liste part avec le fichier", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    const deposer = vi
      .spyOn(apiDepot, "deposerPieceDepot")
      .mockResolvedValue({ recu: true, deja_presente: false });
    rendre();

    fireEvent.keyDown(
      await screen.findByRole("combobox", { name: /Type de document/ }),
      { key: "ArrowDown" },
    );
    fireEvent.click(
      await screen.findByRole("option", { name: /justificatif de domicile/i }),
    );

    const fichier = new File(["a"], "facture.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Déposer une pièce"), {
      target: { files: [fichier] },
    });

    await waitFor(() =>
      expect(deposer).toHaveBeenCalledWith("jeton-x", fichier, "justificatif_domicile"),
    );
  });

  it("après un dépôt, le type revient à « Sans précision » : jamais appliqué en silence au fichier suivant", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    const deposer = vi
      .spyOn(apiDepot, "deposerPieceDepot")
      .mockResolvedValue({ recu: true, deja_presente: false });
    rendre();

    fireEvent.keyDown(
      await screen.findByRole("combobox", { name: /Type de document/ }),
      { key: "ArrowDown" },
    );
    fireEvent.click(
      await screen.findByRole("option", { name: /justificatif de domicile/i }),
    );
    const facture = new File(["a"], "facture.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Déposer une pièce"), {
      target: { files: [facture] },
    });
    await waitFor(() =>
      expect(deposer).toHaveBeenCalledWith("jeton-x", facture, "justificatif_domicile"),
    );

    // Le sélecteur est revenu au placeholder explicite.
    expect(
      screen.getByRole("combobox", { name: /Type de document/ }),
    ).toHaveTextContent("Sans précision");

    const suivant = new File(["b"], "autre.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Déposer une pièce"), {
      target: { files: [suivant] },
    });
    await waitFor(() =>
      expect(deposer).toHaveBeenCalledWith("jeton-x", suivant, null),
    );
  });

  it("l'input file reste accessible au clavier (sr-only, jamais hidden)", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    rendre();

    const input = await screen.findByLabelText("Déposer une pièce");
    expect(input).toHaveClass("sr-only");
    expect(input).not.toHaveClass("hidden");
  });

  it("un rechargement en échec en cours de session se dit et se retente, la vue reste", async () => {
    const lire = vi
      .spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vueDepot())
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(vueDepot());
    vi.spyOn(apiDepot, "deposerPieceDepot").mockResolvedValue({
      recu: true,
      deja_presente: false,
    });
    rendre();

    const fichier = new File(["a"], "cni.pdf", { type: "application/pdf" });
    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [fichier] },
    });

    // L'échec du rechargement s'affiche AVEC la vue déjà chargée.
    expect(await screen.findByText(apiDepot.MESSAGE_CHARGEMENT)).toBeInTheDocument();
    expect(screen.getByText("Bonjour Camille,")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Réessayer/ }));
    await waitFor(() => expect(lire).toHaveBeenCalledTimes(3));
    await waitFor(() =>
      expect(screen.queryByText(apiDepot.MESSAGE_CHARGEMENT)).not.toBeInTheDocument(),
    );
  });

  it("un refus serveur (413) affiche son message sur la ligne du fichier, sans bloquer la suite", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    vi.spyOn(apiDepot, "deposerPieceDepot")
      .mockRejectedValueOnce(
        new ErreurDepotApi(413, "fichier_trop_lourd", "Fichier trop lourd : 25 Mo maximum par document."),
      )
      .mockResolvedValueOnce({ recu: true, deja_presente: false });
    rendre();

    const gros = new File(["a"], "scan.pdf", { type: "application/pdf" });
    const ok = new File(["b"], "cni.pdf", { type: "application/pdf" });
    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [gros, ok] },
    });

    expect(
      await screen.findByText(/scan\.pdf : Fichier trop lourd : 25 Mo maximum par document\./),
    ).toBeInTheDocument();
    expect(await screen.findByText(/cni\.pdf : bien reçue/)).toBeInTheDocument();
  });

  // Contrôle de conformité au dépôt :
  // le client final voit sur SON lien que le document ne va pas, et le
  // change tout de suite au lieu de l'apprendre par son conseiller.
  it("une pièce refusée s'affiche en rouge, avec le texte du serveur et la consigne de redéposer", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    vi.spyOn(apiDepot, "deposerPieceDepot").mockRejectedValue(
      new ErreurDepotApi(
        422,
        "piece_refusee",
        "Votre pièce d'identité a expiré le 12/03/2024 : déposez une pièce en cours de validité.",
        undefined,
        "cni_expiree",
      ),
    );
    rendre();

    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [new File(["a"], "cni.pdf", { type: "application/pdf" })] },
    });

    const ligne = await screen.findByText(
      /cni\.pdf : Votre pièce d'identité a expiré le 12\/03\/2024/,
    );
    expect(ligne).toHaveClass("text-destructive");
    const consigne = screen.getByText("Pièce refusée : à redéposer.");
    expect(consigne).toHaveClass("text-destructive");
  });

  it("un avertissement s'affiche en ambre sous la pièce acceptée", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
    vi.spyOn(apiDepot, "deposerPieceDepot").mockResolvedValue({
      recu: true,
      deja_presente: false,
      verdicts: [
        {
          code: "cni_expire_bientot",
          gravite: "avertissement",
          texte: "Votre pièce d'identité expire dans moins de 3 mois.",
        },
      ],
    });
    rendre();

    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [new File(["a"], "cni.pdf", { type: "application/pdf" })] },
    });

    // La pièce est bien entrée : l'avertissement ne la refuse pas.
    expect(await screen.findByText(/cni\.pdf : bien reçue/)).toBeInTheDocument();
    const avertissement = screen.getByText(
      "Votre pièce d'identité expire dans moins de 3 mois.",
    );
    expect(avertissement.className).toContain("marque-warning-texte");
    expect(avertissement).not.toHaveClass("text-destructive");
  });

  it("les pièces déjà déposées portent leurs verdicts", async () => {
    vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(
      vueDepot({
        pieces_recues: [
          {
            nom_fichier: "avis.pdf",
            type_piece: "avis_imposition",
            deposee_le: "2026-08-13T10:00:00Z",
            verdicts: [
              {
                code: "justificatif_trop_vieux",
                gravite: "bloquant",
                texte: "Ce justificatif date de plus de 3 mois : déposez un document récent.",
              },
            ],
          },
          {
            nom_fichier: "cni.pdf",
            type_piece: "piece_identite",
            deposee_le: "2026-08-14T09:00:00Z",
            verdicts: [],
          },
        ],
      }),
    );
    rendre();

    const verdict = await screen.findByText(
      "Ce justificatif date de plus de 3 mois : déposez un document récent.",
    );
    expect(verdict).toHaveClass("text-destructive");
    // La pièce sans verdict reste une ligne nue.
    expect(screen.getByText("cni.pdf")).toBeInTheDocument();
  });

  it("après un lot, la vue est rechargée : les listes attendues et reçues bougent", async () => {
    const lire = vi
      .spyOn(apiDepot, "lireVueDepot")
      .mockResolvedValueOnce(vueDepot())
      .mockResolvedValueOnce(
        vueDepot({
          pieces_attendues: [
            {
              type: "justificatif_domicile",
              libelle_client: "Un justificatif de domicile de moins de 3 mois",
            },
          ],
          pieces_recues: [
            { nom_fichier: "avis.pdf", type_piece: "avis_imposition", deposee_le: "2026-08-13T10:00:00Z" },
            { nom_fichier: "cni.pdf", type_piece: "piece_identite", deposee_le: "2026-08-14T09:00:00Z" },
          ],
        }),
      );
    vi.spyOn(apiDepot, "deposerPieceDepot").mockResolvedValue({
      recu: true,
      deja_presente: false,
    });
    rendre();

    fireEvent.change(await screen.findByLabelText("Déposer une pièce"), {
      target: { files: [new File(["a"], "cni.pdf", { type: "application/pdf" })] },
    });

    await waitFor(() => expect(lire).toHaveBeenCalledTimes(2));
    // La pièce déposée rejoint la liste des reçues, et la pièce d'identité
    // sort des attendues.
    expect(await screen.findByText("cni.pdf")).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.queryByText(/Votre pièce d'identité en cours de validité/),
      ).not.toBeInTheDocument(),
    );
  });
});
