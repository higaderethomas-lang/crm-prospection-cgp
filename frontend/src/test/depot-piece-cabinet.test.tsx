/**
 * Dépôt d'une pièce du cabinet : choix
 * du fichier, lecture animée, relecture par le CGP, validation.
 * Dates de fixtures en 2000 et 2099 seulement : aucun test ne dépend du jour.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DialogueDepotPiece from "@/components/conformite-cabinet/DialogueDepotPiece";
import { ApiError } from "@/lib/api-core";

const lirePieceMock = vi.fn();
const validerPieceMock = vi.fn();
const abandonnerMock = vi.fn();

vi.mock("@/lib/api-conformite-cabinet", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-conformite-cabinet")>();
  return {
    ...reel,
    lirePiece: (...a: unknown[]) => lirePieceMock(...a),
    validerPiece: (...a: unknown[]) => validerPieceMock(...a),
    abandonnerLecture: (...a: unknown[]) => abandonnerMock(...a),
  };
});

const FICHIER = new File(["%PDF"], "rc-pro.pdf", { type: "application/pdf" });

function lecture(surcharge: Record<string, unknown> = {}) {
  return {
    piece_id: "p9", code: "rc_pro", mode: "ocr",
    valeurs_lues: {
      assureur: "Hiscox", numero_police: "POL-2000", montant_sinistre: 1500000,
      montant_annee: 2000000, date_debut: "2000-01-01", date_fin: "2099-12-31",
    },
    controles: [],
    ...surcharge,
  };
}

let client: QueryClient;
const onFermer = vi.fn();

function rendre(code = "rc_pro", libelle = "Attestation RC pro") {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DialogueDepotPiece
        cabinetId="c1" code={code} libelle={libelle}
        utilisateurId="u-moreau" ouvert onFermer={onFermer}
      />
    </QueryClientProvider>,
  );
}

function choisirFichier() {
  const champ = document.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(champ, { target: { files: [FICHIER] } });
}

beforeEach(() => {
  lirePieceMock.mockReset();
  validerPieceMock.mockReset();
  abandonnerMock.mockReset();
  onFermer.mockReset();
});

describe("DialogueDepotPiece", () => {
  it("propose d'abord le choix du fichier (PDF, JPEG, PNG)", () => {
    rendre();
    const champ = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(champ.accept).toContain("application/pdf");
    expect(champ.accept).toContain("image/jpeg");
    expect(champ.accept).toContain("image/png");
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("l'orbe de lecture est rendue tant que la lecture n'a pas répondu, puis disparaît", async () => {
    let finir: (v: unknown) => void = () => {};
    lirePieceMock.mockReturnValue(new Promise((r) => { finir = r; }));
    rendre();
    choisirFichier();
    // L'orbe « searching » à la place de la barre indéterminée.
    const attente = await screen.findByRole("status");
    expect(attente).toHaveTextContent("Lecture de la pièce en cours…");
    expect(screen.getByTestId("orbe-attente")).toHaveAttribute("data-etat", "searching");
    expect(lirePieceMock).toHaveBeenCalledWith("c1", "rc_pro", FICHIER, { utilisateurId: "u-moreau", assureurId: undefined });
    finir(lecture());
    await screen.findByLabelText("Assureur");
    expect(screen.queryByText("Lecture de la pièce en cours…")).not.toBeInTheDocument();
  });

  it("les valeurs lues pré-remplissent les champs, les contrôles s'affichent en rouge en tête", async () => {
    lirePieceMock.mockResolvedValue(lecture({ controles: ["Plafond par sinistre inférieur au seuil"] }));
    rendre();
    choisirFichier();
    expect(await screen.findByLabelText("Assureur")).toHaveValue("Hiscox");
    expect(screen.getByLabelText("Numéro de police")).toHaveValue("POL-2000");
    expect(screen.getByLabelText("Plafond par sinistre (€)")).toHaveValue("1500000");
    expect(screen.getByLabelText("Date d'expiration")).toHaveValue("31/12/2099");
    expect(screen.getByText("Plafond par sinistre inférieur au seuil")).toHaveClass("text-destructive");
  });

  it("Valider envoie les valeurs corrigées puis invalide l'évaluation", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    validerPieceMock.mockResolvedValue({});
    rendre();
    const invalider = vi.spyOn(client, "invalidateQueries");
    choisirFichier();
    const assureur = await screen.findByLabelText("Assureur");
    fireEvent.change(assureur, { target: { value: "Hiscox SA" } });
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    await waitFor(() => expect(validerPieceMock).toHaveBeenCalledTimes(1));
    const [cab, piece, corps] = validerPieceMock.mock.calls[0];
    expect(cab).toBe("c1");
    expect(piece).toBe("p9");
    expect(corps.valeurs.assureur).toBe("Hiscox SA");
    expect(corps.valeurs.montant_sinistre).toBe("1500000");
    expect(corps.date_expiration).toBe("2099-12-31");
    await waitFor(() => expect(onFermer).toHaveBeenCalled());
    expect(invalider).toHaveBeenCalledWith({ queryKey: ["conformite-cabinet", "c1"] });
  });

  it("RC pro : plus de statuts couverts à cocher (une seule police, celle de la COA)", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    expect(screen.queryByText("Statuts couverts")).toBeNull();
  });

  it("formation : statuts couverts COA et Carte T seulement", async () => {
    lirePieceMock.mockResolvedValue(lecture({ code: "formation", valeurs_lues: { heures: 7 } }));
    rendre("formation", "Attestations de formation, par personne");
    choisirFichier();
    expect(await screen.findByText("Statuts couverts")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "COA" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Carte T" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "CIF" })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "IOBSP" })).toBeNull();
  });

  it("attestation d'habilitation carte T : nom, numéro de carte, date de fin", async () => {
    lirePieceMock.mockResolvedValue(lecture({
      code: "attestation_habilitation",
      valeurs_lues: { nom_personne: "Jean Moreau", numero_carte: "CPI-2000", date_fin: "2099-06-30" },
    }));
    validerPieceMock.mockResolvedValue({});
    rendre("attestation_habilitation", "Attestation d'habilitation (carte T)");
    choisirFichier();
    expect(await screen.findByLabelText("Nom de la personne")).toHaveValue("Jean Moreau");
    expect(screen.getByLabelText("Numéro de carte")).toHaveValue("CPI-2000");
    expect(screen.getByLabelText("Date d'expiration")).toHaveValue("30/06/2099");
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    await waitFor(() => expect(validerPieceMock).toHaveBeenCalledTimes(1));
    expect(validerPieceMock.mock.calls[0][2].date_expiration).toBe("2099-06-30");
  });

  it("mode manuel : bandeau et champs vides", async () => {
    lirePieceMock.mockResolvedValue(lecture({ mode: "manuel", valeurs_lues: {} }));
    rendre();
    choisirFichier();
    expect(await screen.findByText("Lecture automatique indisponible : saisissez les valeurs")).toBeInTheDocument();
    expect(screen.getByLabelText("Assureur")).toHaveValue("");
  });

  it("503 : message d'indisponibilité et retour au choix du fichier", async () => {
    lirePieceMock.mockRejectedValue(new ApiError(503, "ocr_indisponible", "OCR indisponible"));
    rendre();
    choisirFichier();
    expect(await screen.findByText("L'analyse est momentanément indisponible. Réessayez.")).toBeInTheDocument();
    expect(document.querySelector('input[type="file"]')).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("un montant non numérique refusé en 422 s'affiche sous son champ", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    validerPieceMock.mockRejectedValue(
      new ApiError(422, "champs_invalides", "Valeur numérique attendue.", { "valeurs.montant_sinistre": "un nombre est attendu" }),
    );
    rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    fireEvent.change(screen.getByLabelText("Plafond par sinistre (€)"), { target: { value: "beaucoup" } });
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    const msg = await screen.findByText("un nombre est attendu");
    expect(msg).toHaveClass("typo-erreur-champ");
    expect(onFermer).not.toHaveBeenCalled();
  });

  it("fermer pendant Valider ne lance aucun DELETE concurrent", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    let finir: (v: unknown) => void = () => {};
    validerPieceMock.mockReturnValue(new Promise((r) => { finir = r; }));
    const { unmount } = rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    await waitFor(() => expect(validerPieceMock).toHaveBeenCalled());
    unmount();
    finir({});
    expect(abandonnerMock).not.toHaveBeenCalled();
  });

  it("422 sans détail rattaché à un champ : la phrase du serveur s'affiche", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    validerPieceMock.mockRejectedValue(new ApiError(422, "champs_invalides", "Pièce refusée par le serveur.", {}));
    rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    expect(await screen.findByText("Pièce refusée par le serveur.")).toBeInTheDocument();
  });

  it("422 `body.date_expiration` s'affiche sous la date d'expiration", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    validerPieceMock.mockRejectedValue(new ApiError(422, "champs_invalides", "Invalide.", { "body.date_expiration": "requise" }));
    rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    expect(await screen.findByText("requise")).toHaveClass("typo-erreur-champ");
  });

  it("422 Pydantic générique avec détail non rattaché : le détail lisible s'affiche", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    validerPieceMock.mockRejectedValue(
      new ApiError(422, "champs_invalides", "Corps de requête invalide.", { "body.champ_inconnu": "valeur manquante" }),
    );
    rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    expect(await screen.findByText(/valeur manquante/)).toBeInTheDocument();
    expect(screen.queryByText("Corps de requête invalide.")).not.toBeInTheDocument();
  });

  it("Annuler retire le brouillon lu", async () => {
    lirePieceMock.mockResolvedValue(lecture());
    abandonnerMock.mockResolvedValue(undefined);
    rendre();
    choisirFichier();
    await screen.findByLabelText("Assureur");
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(abandonnerMock).toHaveBeenCalledWith("c1", "p9"));
    await waitFor(() => expect(onFermer).toHaveBeenCalled());
  });

  it("Kbis : la date d'expiration n'est pas exigée, la date du document suffit", async () => {
    lirePieceMock.mockResolvedValue({
      piece_id: "p8", code: "kbis", mode: "ocr", controles: [],
      valeurs_lues: { denomination: "Cabinet Moreau", siren: "123456789", date_document: "2000-03-01" },
    });
    validerPieceMock.mockResolvedValue({});
    rendre("kbis", "Kbis de moins de 3 mois");
    choisirFichier();
    await screen.findByLabelText("Dénomination");
    expect(screen.queryByLabelText("Date d'expiration")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Valider" }));
    await waitFor(() => expect(validerPieceMock).toHaveBeenCalled());
    const corps = validerPieceMock.mock.calls[0][2];
    expect(corps.date_document).toBe("2000-03-01");
    expect(corps.date_expiration).toBeNull();
  });
});
