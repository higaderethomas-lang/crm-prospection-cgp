/**
 * Dépôt groupé de « Ma conformité » : la zone, la file de
 * rangement avec progression (3 en parallèle), le récapitulatif (rangé, à
 * ranger, changement de type, Tout ranger avec un 422, fermeture qui retire
 * les brouillons). Dates de fixtures en 2000 et 2099 seulement.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MaConformite from "@/components/conformite-cabinet/MaConformite";
import { ApiError } from "@/lib/api-core";
import type { EvaluationCabinet, RangementPiece } from "@/lib/api-conformite-cabinet";

const lireConformiteMock = vi.fn();
const rangerMock = vi.fn();
const lirePieceMock = vi.fn();
const validerMock = vi.fn();
const abandonMock = vi.fn();

vi.mock("@/lib/api-conformite-cabinet", async (importOriginal) => {
  const reel = await importOriginal<typeof import("@/lib/api-conformite-cabinet")>();
  return {
    ...reel,
    lireConformite: (...a: unknown[]) => lireConformiteMock(...a),
    rangerPiece: (...a: unknown[]) => rangerMock(...a),
    lirePiece: (...a: unknown[]) => lirePieceMock(...a),
    validerPiece: (...a: unknown[]) => validerMock(...a),
    abandonnerLecture: (...a: unknown[]) => abandonMock(...a),
  };
});

const ligne = (code: string, libelle: string, detail: EvaluationCabinet["blocs"][0]["lignes"][0]["detail"] = []) => ({
  code, libelle, statut: "manquant" as const, raisons: [], piece_id: null,
  depose_le: null, date_expiration: null, detail,
});

const EVALUATION = {
  agrements: ["coa"],
  blocs: [
    {
      code: "socle", libelle: "Socle commun", conformes: 0, total: 3,
      lignes: [
        ligne("kbis", "Kbis de moins de 3 mois"),
        ligne("rc_pro", "Attestation RC pro"),
        ligne("formation_coa", "Formation COA", [
          { libelle: "Jean Moreau", statut: "manquant", raisons: [], piece_id: null, utilisateur_id: "u-moreau" },
          { libelle: "Hélène Garnier", statut: "manquant", raisons: [], piece_id: null, utilisateur_id: "u-garnier" },
        ]),
        ligne("cadre_declare", "Cadre de conseil déclaré"),
      ],
    },
  ],
  conformes: 0, total: 3, verdict: "non_conforme",
  cabinet: {
    agrement_coa: true, agrement_carte_t: false, categorie_orias_assurance: "coa",
    association: null, encaisse_des_fonds: false, agrements_declares_le: "2000-01-02T00:00:00Z",
    categorie_courtier: "b", niveau_conseil: 1, evaluation_periodique_souscrite: false,
    assureurs_plus_33_pct: [],
  },
  cadre_par_defaut: { categorie_orias_assurance: "coa", categorie_courtier: "b", niveau_conseil: 1, evaluation_periodique_souscrite: false },
  mandant: { nom: "Courtage Exemple", orias: "99000001", association: "CNCEF Assurance" },
  hors_cadre: [],
  ia_disponible: true,
} as unknown as EvaluationCabinet;

function rangee(nom: string, surcharge: Partial<RangementPiece> = {}): RangementPiece {
  return {
    nom_fichier: nom, statut: "range", piece_id: `p-${nom}`, code: "rc_pro",
    utilisateur_id: null, assureur_id: null, certitude: "sure", candidats: [], motif: null,
    mode: "ocr", valeurs_lues: { assureur: "Hiscox", montant_sinistre: 1500000 }, controles: [],
    ...surcharge,
  };
}

function aRanger(nom: string, motif = "Type de pièce non reconnu"): RangementPiece {
  return {
    nom_fichier: nom, statut: "a_ranger", piece_id: null, code: null, utilisateur_id: null,
    assureur_id: null, certitude: "a_confirmer", candidats: [], motif, mode: null,
    valeurs_lues: {}, controles: [],
  };
}

const pdf = (nom: string) => new File(["%PDF"], nom, { type: "application/pdf" });

function rendre(props: { peutEcrire: boolean; utilisateurId?: string } = { peutEcrire: true }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MaConformite cabinetId="c1" {...props} />
    </QueryClientProvider>,
  );
}

async function deposer(...noms: string[]) {
  const champ = (await screen.findByLabelText("Fichiers à déposer")) as HTMLInputElement;
  fireEvent.change(champ, { target: { files: noms.map(pdf) } });
}

/** Le récapitulatif, une fois l'analyse de toutes les pièces finie. */
async function recap() {
  const dialogue = await screen.findByRole("dialog", { name: "Récapitulatif du dépôt" });
  await waitFor(() => expect(within(dialogue).queryByText(/^Analyse \d+ \/ \d+$/)).toBeNull());
  return dialogue;
}
const carte = (nom: string) => document.querySelector(`[data-fichier="${nom}"]`) as HTMLElement;

beforeEach(() => {
  for (const m of [lireConformiteMock, rangerMock, lirePieceMock, validerMock, abandonMock]) m.mockReset();
  lireConformiteMock.mockResolvedValue(EVALUATION);
  abandonMock.mockResolvedValue(undefined);
});

describe("Dépôt groupé", () => {
  it("la zone s'offre à qui peut déposer, pas à un simple lecteur", async () => {
    const { unmount } = rendre({ peutEcrire: true });
    const zone = await screen.findByRole("region", { name: "Tout déposer d'un coup" });
    expect(within(zone).getByRole("button", { name: "Choisir des fichiers" })).toBeInTheDocument();
    unmount();

    // Un conseiller de la formation dépose sa propre attestation.
    const conseiller = rendre({ peutEcrire: false, utilisateurId: "u-moreau" });
    expect(await screen.findByRole("region", { name: "Tout déposer d'un coup" })).toBeInTheDocument();
    conseiller.unmount();

    rendre({ peutEcrire: false, utilisateurId: "u-ailleurs" });
    await screen.findByText("Checklist conformité annuelle");
    expect(screen.queryByRole("region", { name: "Tout déposer d'un coup" })).not.toBeInTheDocument();
  });

  it("analyse fichier par fichier, 3 au plus en parallèle, avec la progression", async () => {
    const finir: Array<(r: RangementPiece) => void> = [];
    rangerMock.mockImplementation((_c: string, f: File) => new Promise((r) => {
      finir.push(() => r(rangee(f.name)));
    }));
    rendre();
    await deposer("a.pdf", "b.pdf", "c.pdf", "d.pdf");
    expect(await screen.findByText("Analyse 0 / 4")).toBeInTheDocument();
    expect(rangerMock).toHaveBeenCalledTimes(3);
    expect(rangerMock.mock.calls[0][0]).toBe("c1");
    finir[0](rangee("a.pdf"));
    expect(await screen.findByText("Analyse 1 / 4")).toBeInTheDocument();
    await waitFor(() => expect(rangerMock).toHaveBeenCalledTimes(4));
    finir.slice(1).forEach((f) => f(rangee("x")));
    const dialogue = await recap();
    expect(within(dialogue).getByText("Rangées (4)")).toBeInTheDocument();
  });

  it("le récap montre la destination, les valeurs lues, les contrôles et ce qui reste à ranger", async () => {
    rangerMock.mockImplementation((_c: string, f: File) => Promise.resolve(
      f.name === "scan.pdf" ? aRanger("scan.pdf") : rangee("rc.pdf", {
        certitude: "a_confirmer", controles: ["Plafond par sinistre inférieur à 1 500 000 €"],
      }),
    ));
    rendre();
    await deposer("rc.pdf", "scan.pdf");
    await recap();
    const rc = carte("rc.pdf");
    expect(within(rc).getByText(/→ Attestation RC pro/)).toBeInTheDocument();
    expect(within(rc).getByText("Assureur : Hiscox")).toBeInTheDocument();
    expect(within(rc).getByText("À confirmer")).toBeInTheDocument();
    expect(within(rc).getByText(/Plafond par sinistre inférieur/)).toHaveClass("typo-erreur-champ");
    const scan = carte("scan.pdf");
    expect(screen.getByText("À ranger à la main (1)")).toBeInTheDocument();
    expect(within(scan).getByText("Type de pièce non reconnu")).toBeInTheDocument();
  });

  it("changer le type retire le brouillon et relit le même fichier", async () => {
    rangerMock.mockResolvedValue(rangee("rc.pdf"));
    lirePieceMock.mockResolvedValue({ piece_id: "p-neuf", code: "kbis", mode: "ocr", valeurs_lues: {}, controles: [] });
    rendre();
    await deposer("rc.pdf");
    await recap();
    fireEvent.change(screen.getByLabelText("Type de rc.pdf"), { target: { value: "kbis" } });
    await waitFor(() => expect(lirePieceMock).toHaveBeenCalled());
    expect(abandonMock).toHaveBeenCalledWith("c1", "p-rc.pdf");
    const [cab, code, fichier] = lirePieceMock.mock.calls[0];
    expect([cab, code, (fichier as File).name]).toEqual(["c1", "kbis", "rc.pdf"]);
    await waitFor(() => expect(within(carte("rc.pdf")).getByText(/→ Kbis de moins de 3 mois/)).toBeInTheDocument());
  });

  it("une pièce à ranger se range par le sélecteur, personne comprise", async () => {
    rangerMock.mockResolvedValue(aRanger("f.pdf", "Personne concernée non retrouvée"));
    lirePieceMock.mockResolvedValue({ piece_id: "p-f", code: "formation", mode: "ocr", valeurs_lues: { heures: 15 }, controles: [] });
    rendre();
    await deposer("f.pdf");
    await recap();
    fireEvent.change(screen.getByLabelText("Type de f.pdf"), { target: { value: "formation" } });
    // Sans la personne, rien ne part.
    await screen.findByLabelText("Personne de f.pdf");
    expect(lirePieceMock).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Personne de f.pdf"), { target: { value: "u-garnier" } });
    await waitFor(() => expect(lirePieceMock).toHaveBeenCalled());
    expect(lirePieceMock.mock.calls[0][3]).toEqual({ utilisateurId: "u-garnier", assureurId: undefined });
    expect(await screen.findByText("Rangées (1)")).toBeInTheDocument();
    expect(within(carte("f.pdf")).getByText(/→ Attestation de formation \(Hélène Garnier\)/)).toBeInTheDocument();
  });

  it("Tout ranger valide les brouillons ; un 422 reste à compléter et s'ouvre dans le dialogue", async () => {
    rangerMock.mockImplementation((_c: string, f: File) => Promise.resolve(rangee(f.name)));
    validerMock.mockImplementation((_c: string, pieceId: string) => (pieceId === "p-b.pdf"
      ? Promise.reject(new ApiError(422, "champs_invalides", "Date d'expiration requise.", { date_expiration: "requise" }))
      : Promise.resolve(EVALUATION)));
    rendre();
    await deposer("a.pdf", "b.pdf");
    await recap();
    fireEvent.click(screen.getByRole("button", { name: "Tout ranger" }));
    expect(await screen.findByText("1 pièce rangée, 1 à compléter")).toBeInTheDocument();
    expect(validerMock).toHaveBeenCalledTimes(2);
    // Le corps est celui du dialogue de dépôt, construit des valeurs lues.
    expect(validerMock.mock.calls[0][2]).toMatchObject({
      valeurs: { assureur: "Hiscox", montant_sinistre: "1500000" },
      date_expiration: null,
    });
    expect(screen.getByText("À compléter (1)")).toBeInTheDocument();
    expect(carte("a.pdf")).toBeNull();
    fireEvent.click(within(carte("b.pdf")).getByRole("button", { name: "Compléter" }));
    const depot = await screen.findByRole("dialog", { name: "Attestation RC pro" });
    expect(within(depot).getByLabelText("Assureur")).toHaveValue("Hiscox");
    expect(within(depot).getByRole("button", { name: "Valider" })).toBeInTheDocument();
  });

  it("fermer sans ranger demande confirmation dans l'écran puis retire les brouillons", async () => {
    const confirmation = vi.spyOn(window, "confirm");
    rangerMock.mockImplementation((_c: string, f: File) => Promise.resolve(
      f.name === "scan.pdf" ? aRanger("scan.pdf") : rangee(f.name),
    ));
    rendre();
    await deposer("a.pdf", "b.pdf", "scan.pdf");
    const dialogue = await recap();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Fermer" }));
    expect(await screen.findByText(/Fermer sans ranger \? 2 pièces lues seront retirées/)).toBeInTheDocument();
    expect(abandonMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Retirer et fermer" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(abandonMock.mock.calls.map((c) => c[1]).sort()).toEqual(["p-a.pdf", "p-b.pdf"]);
    expect(confirmation).not.toHaveBeenCalled();
  });

  it("écarter un fichier retire son brouillon", async () => {
    rangerMock.mockResolvedValue(rangee("a.pdf"));
    rendre();
    await deposer("a.pdf");
    await recap();
    fireEvent.click(within(carte("a.pdf")).getByRole("button", { name: "Écarter" }));
    await waitFor(() => expect(carte("a.pdf")).toBeNull());
    expect(abandonMock).toHaveBeenCalledWith("c1", "p-a.pdf");
  });

  it("démonté pendant l'analyse : brouillons reçus et à venir retirés", async () => {
    const finir: Record<string, () => void> = {};
    rangerMock.mockImplementation((_c: string, f: File) => new Promise((r) => {
      finir[f.name] = () => r(rangee(f.name));
    }));
    const { unmount } = rendre();
    await deposer("a.pdf", "b.pdf");
    await waitFor(() => expect(rangerMock).toHaveBeenCalledTimes(2));
    finir["a.pdf"]();
    await screen.findByText("Analyse 1 / 2");
    unmount();
    expect(abandonMock).toHaveBeenCalledWith("c1", "p-a.pdf");
    finir["b.pdf"]();
    await waitFor(() => expect(abandonMock).toHaveBeenCalledWith("c1", "p-b.pdf"));
  });

  it("fermé pendant l'analyse : confirmation, retrait, l'analyse s'arrête", async () => {
    const finir: Record<string, () => void> = {};
    rangerMock.mockImplementation((_c: string, f: File) => new Promise((r) => {
      finir[f.name] = () => r(rangee(f.name));
    }));
    rendre();
    await deposer("a.pdf", "b.pdf", "c.pdf", "d.pdf", "e.pdf");
    await waitFor(() => expect(rangerMock).toHaveBeenCalledTimes(3));
    finir["a.pdf"]();
    await screen.findByText("Analyse 1 / 5");
    // L'ouvrier libéré a pris d.pdf.
    await waitFor(() => expect(rangerMock).toHaveBeenCalledTimes(4));
    const dialogue = screen.getByRole("dialog", { name: "Récapitulatif du dépôt" });
    fireEvent.click(within(dialogue).getByRole("button", { name: "Fermer" }));
    expect(await screen.findByText(/l'analyse en cours est abandonnée/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retirer et fermer" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(abandonMock).toHaveBeenCalledWith("c1", "p-a.pdf");
    finir["b.pdf"]();
    finir["c.pdf"]();
    finir["d.pdf"]();
    await waitFor(() => expect(abandonMock).toHaveBeenCalledWith("c1", "p-d.pdf"));
    expect(abandonMock).toHaveBeenCalledWith("c1", "p-b.pdf");
    expect(abandonMock).toHaveBeenCalledWith("c1", "p-c.pdf");
    // e.pdf n'est jamais parti.
    expect(rangerMock).toHaveBeenCalledTimes(4);
  });

  it("fermé pendant un reclassement : le brouillon qui revient est retiré", async () => {
    rangerMock.mockResolvedValue(rangee("rc.pdf"));
    let finirLecture: (v: unknown) => void = () => {};
    lirePieceMock.mockReturnValue(new Promise((r) => { finirLecture = r; }));
    rendre();
    await deposer("rc.pdf");
    const dialogue = await recap();
    fireEvent.change(screen.getByLabelText("Type de rc.pdf"), { target: { value: "kbis" } });
    await waitFor(() => expect(lirePieceMock).toHaveBeenCalled());
    fireEvent.click(within(dialogue).getByRole("button", { name: "Fermer" }));
    fireEvent.click(await screen.findByRole("button", { name: "Retirer et fermer" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    finirLecture({ piece_id: "p-neuf", code: "kbis", mode: "ocr", valeurs_lues: {}, controles: [] });
    await waitFor(() => expect(abandonMock).toHaveBeenCalledWith("c1", "p-neuf"));
  });
});
