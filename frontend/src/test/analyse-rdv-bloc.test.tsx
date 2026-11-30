/**
 * L'analyse IA d'un rendez-vous se dépose depuis sa carte de la section
 * Rendez-vous : UN seul dépôt, « Déposer le compte rendu ou l'audio », qui
 * accepte la transcription (texte, PDF) et l'audio. Aucun appel réel : le
 * client d'API est doublé.
 *
 * L'IA est facultative : sans clé (`ia_disponible` faux, ou 409
 * `mistral_non_configure`), le dépôt se dit désactivé et renvoie vers
 * Réglages.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

import { AnalyseRdvBloc } from "@/components/crm/AnalyseRdvBloc";
import { RendezVousSection } from "@/components/crm/RendezVousSection";
import { estUnAudio, recapAnalyse, reduireOccupation } from "@/lib/analyse-rdv";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { AnalyseRendezVousReponse, ElementRendezVous } from "@/lib/api-types";


function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const rendu = render(
    <QueryClientProvider client={client}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>,
  );
  return { client, ...rendu };
}

function rdv(surcharges: Partial<ElementRendezVous> = {}): ElementRendezVous {
  return {
    id: "rdv1",
    type: "bilan_patrimonial",
    date_prevue: "2026-08-03",
    heure_prevue: null,
    statut: "honore",
    motif_non_honore: null,
    commentaire: "Bilan fait.",
    titre: null,
    created_at: "2026-08-03T09:00:00Z",
    ...surcharges,
  };
}

function reponse(surcharges: Partial<AnalyseRendezVousReponse> = {}): AnalyseRendezVousReponse {
  return {
    analyse_id: "a1",
    resume: "Résumé du rendez-vous.",
    connaissance_client: "Situation\n- marié",
    champs_appliques: [
      { champ: "personne1.profession", valeur: "Architecte", certitude: "affirme", citation: "je suis architecte" },
      { champ: "impotRevenu", valeur: "12000", certitude: "affirme", citation: "12 000 d'impôt" },
    ],
    a_confirmer: [
      { champ: "tmi", valeur: "30%", certitude: "suppose", citation: "je crois 30", proposition_id: "prop1" },
    ],
    conflits: [],
    // Un COMPTEUR d'éléments de patrimoine ajoutés, jamais un montant : une
    // valeur irréaliste comme 250_000 verrouillerait un affichage en euros.
    patrimoine_ajoute: 3,
    ...surcharges,
  };
}

const bloc = (
  <AnalyseRdvBloc personneId="p1" rdvId="rdv1" desactive={false} onOccupation={() => {}} />
);

const deposerFichier = (nomAccessible: string, fichier: File) =>
  fireEvent.change(screen.getByLabelText(nomAccessible), { target: { files: [fichier] } });

beforeEach(() => {
  vi.restoreAllMocks();
});

const DEPOT = "Déposer le compte rendu ou l'audio";

describe("AnalyseRdvBloc dans la carte de rendez-vous", () => {
  it("chaque carte porte un seul dépôt, le compte rendu ou l'audio", async () => {
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({ elements: [rdv()] });
    renderAvecQuery(<RendezVousSection personneId="p1" />);

    expect(await screen.findByLabelText(DEPOT)).toBeInTheDocument();
    const accepte = (screen.getByLabelText(DEPOT) as HTMLInputElement).accept;
    // Les formats d'avant restent acceptés : transcript texte, PDF, audio.
    for (const format of [".txt", ".vtt", ".pdf", "application/pdf", "audio/*", ".mp3", ".m4a", ".wav"]) {
      expect(accepte).toContain(format);
    }
  });

  it("plus d'enregistrement au micro ni d'ancien dépôt en double", async () => {
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({ elements: [rdv()] });
    renderAvecQuery(<RendezVousSection personneId="p1" />);
    await screen.findByLabelText(DEPOT);
    expect(screen.queryByRole("button", { name: /micro/i })).toBeNull();
    expect(screen.queryByLabelText("Déposer l'audio")).toBeNull();
    expect(screen.queryByLabelText("Déposer le transcript")).toBeNull();
    expect(screen.queryByText("Analyser le rendez-vous")).toBeNull();
  });

  it("un transcript déposé part à l'analyse : récapitulatif et invalidations", async () => {
    const analyser = vi
      .spyOn(api, "analyserTranscriptRendezVous")
      .mockResolvedValue(reponse());
    const { client } = renderAvecQuery(bloc);
    const spy = vi.spyOn(client, "invalidateQueries");

    deposerFichier(
      DEPOT,
      new File(["Conseiller : bonjour."], "rdv.txt", { type: "text/plain" }),
    );

    await waitFor(() =>
      expect(analyser).toHaveBeenCalledWith("p1", "rdv1", "Conseiller : bonjour."),
    );
    /* SOUS LE BLOC, là où son refus s'écrit déjà : l'analyse tourne
       plusieurs secondes, elle doit dire ce qu'elle a trouvé. */
    expect(
      await screen.findByText(
        "Rendez-vous analysé : 2 champs remplis, 1 à confirmer, 0 conflit, patrimoine : 3 éléments ajoutés.",
      ),
    ).toBeInTheDocument();
    const cles = spy.mock.calls.map(([f]) => JSON.stringify(f?.queryKey));
    expect(cles).toContain(JSON.stringify(["crm", "rendez-vous", "p1"]));
    // Toutes les fiches : l'écran d'un foyer montre celle du porteur.
    expect(cles).toContain(JSON.stringify(["fiche-patrimoniale"]));
    expect(cles).toContain(JSON.stringify(["crm", "propositions-transcript", "p1"]));
  });

  it("un compte rendu PDF part en multipart vers l'endpoint PDF", async () => {
    const analyserPdf = vi
      .spyOn(api, "analyserTranscriptPdfRendezVous")
      .mockResolvedValue(reponse());
    const analyserTexte = vi.spyOn(api, "analyserTranscriptRendezVous");
    renderAvecQuery(bloc);

    const pdf = new File(["%PDF-1.4 contenu"], "rdv.pdf", { type: "application/pdf" });
    deposerFichier(DEPOT, pdf);

    await waitFor(() => expect(analyserPdf).toHaveBeenCalledWith("p1", "rdv1", pdf));
    expect(analyserTexte).not.toHaveBeenCalled();
  });

  it("un audio déposé part à la transcription, et le bouton le dit", async () => {
    const analyserAudio = vi
      .spyOn(api, "analyserAudioRendezVous")
      .mockReturnValue(new Promise(() => {}));
    const analyserTexte = vi.spyOn(api, "analyserTranscriptRendezVous");
    renderAvecQuery(bloc);

    const audio = new File(["a"], "rdv.m4a", { type: "" });
    deposerFichier(DEPOT, audio);

    await waitFor(() => expect(analyserAudio).toHaveBeenCalledWith("p1", "rdv1", audio));
    // L'orbe « listening » dit la transcription ; le bouton
    // garde son nom, gelé.
    expect(await screen.findByText("Transcription de l'enregistrement…")).toBeInTheDocument();
    expect(screen.getByTestId("orbe-attente")).toHaveAttribute("data-etat", "listening");
    expect(screen.getByLabelText(DEPOT)).toBeDisabled();
    expect(analyserTexte).not.toHaveBeenCalled();
  });

  it("estUnAudio reconnaît l'audio à son type ou à son extension", () => {
    expect(estUnAudio(new File(["a"], "x.bin", { type: "audio/mpeg" }))).toBe(true);
    expect(estUnAudio(new File(["a"], "rdv.WAV", { type: "" }))).toBe(true);
    expect(estUnAudio(new File(["a"], "compte-rendu.pdf", { type: "application/pdf" }))).toBe(false);
    expect(estUnAudio(new File(["a"], "notes.txt", { type: "text/plain" }))).toBe(false);
  });

  it("un PDF au-delà de 25 Mo est refusé côté client, sans appel serveur", async () => {
    const analyserPdf = vi.spyOn(api, "analyserTranscriptPdfRendezVous");
    renderAvecQuery(bloc);

    const lourd = new File(["x"], "rdv.pdf", { type: "application/pdf" });
    Object.defineProperty(lourd, "size", { value: 26 * 1024 * 1024 });
    deposerFichier(DEPOT, lourd);

    expect(await screen.findByText("PDF trop lourd : 25 Mo maximum.")).toBeInTheDocument();
    expect(analyserPdf).not.toHaveBeenCalled();
  });

  it("pendant l'analyse, l'orbe « working » dit Analyse du compte rendu et le dépôt se gèle", async () => {
    vi.spyOn(api, "analyserTranscriptRendezVous").mockReturnValue(new Promise(() => {}));
    renderAvecQuery(bloc);

    deposerFichier(DEPOT, new File(["texte"], "rdv.txt", { type: "text/plain" }));

    expect(await screen.findByText("Analyse du compte rendu…")).toBeInTheDocument();
    expect(screen.getByTestId("orbe-attente")).toHaveAttribute("data-etat", "working");
    expect(screen.getByLabelText(DEPOT)).toBeDisabled();
  });

  it("409 mistral_non_configure : le dépôt se dit désactivé et renvoie vers Réglages", async () => {
    vi.spyOn(api, "analyserTranscriptRendezVous").mockRejectedValue(
      new ApiError(409, "mistral_non_configure", "Clé absente."),
    );
    renderAvecQuery(bloc);

    deposerFichier(DEPOT, new File(["texte"], "rdv.txt", { type: "text/plain" }));

    expect(
      await screen.findByText(/Analyse par IA désactivée : aucune clé Mistral/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Poser la clé dans Réglages" }))
      .toHaveAttribute("href", "/reglages?section=compte&rubrique=cles-api");
    await waitFor(() => expect(screen.getByLabelText(DEPOT)).toBeDisabled());
  });

  it("sans clé connue de /moi : dépôt désactivé d'emblée, aucun appel", async () => {
    const analyser = vi.spyOn(api, "analyserTranscriptRendezVous");
    const { client } = renderAvecQuery(bloc);
    act(() => {
      client.setQueryData(["moi"], {
        id: "u1", email: "conseiller@exemple.fr", nom: "Martin", prenom: "Claire",
        role_global: null, ia_disponible: false,
      });
    });

    expect(await screen.findByText(/Analyse par IA désactivée/)).toBeInTheDocument();
    expect(screen.getByLabelText(DEPOT)).toBeDisabled();
    deposerFichier(DEPOT, new File(["texte"], "rdv.txt", { type: "text/plain" }));
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(analyser).not.toHaveBeenCalled();
  });

  it("422 : le message du serveur s'affiche tel quel", async () => {
    vi.spyOn(api, "analyserAudioRendezVous").mockRejectedValue(
      new ApiError(422, "audio_inaudible", "L'audio est inaudible."),
    );
    renderAvecQuery(bloc);

    deposerFichier(DEPOT, new File(["a"], "rdv.mp3", { type: "audio/mpeg" }));

    expect(await screen.findByText("L'audio est inaudible.")).toBeInTheDocument();
  });

  it("un audio au-delà de 25 Mo est refusé côté client, sans appel serveur", async () => {
    const analyser = vi.spyOn(api, "analyserAudioRendezVous");
    renderAvecQuery(bloc);

    const lourd = new File(["a"], "long.mp3", { type: "audio/mpeg" });
    Object.defineProperty(lourd, "size", { value: 26 * 1024 * 1024 });
    deposerFichier(DEPOT, lourd);

    expect(
      await screen.findByText(/Fichier audio trop lourd : 25 Mo maximum/),
    ).toBeInTheDocument();
    expect(analyser).not.toHaveBeenCalled();
  });

  it("un transcript vide est refusé côté client", async () => {
    const analyser = vi.spyOn(api, "analyserTranscriptRendezVous");
    renderAvecQuery(bloc);

    deposerFichier(DEPOT, new File(["   "], "vide.txt", { type: "text/plain" }));

    expect(await screen.findByText("Le fichier de transcription est vide.")).toBeInTheDocument();
    expect(analyser).not.toHaveBeenCalled();
  });

  /* Voie transcription texte : plafond AVANT lecture, voie occupée pendant
     la lecture, échec de lecture dit dans l'encart. */
  it("un transcript texte au-delà de 25 Mo est refusé avant toute lecture", async () => {
    const analyser = vi.spyOn(api, "analyserTranscriptRendezVous");
    renderAvecQuery(bloc);

    const lourd = new File(["x"], "long.txt", { type: "text/plain" });
    Object.defineProperty(lourd, "size", { value: 26 * 1024 * 1024 });
    const lire = vi.spyOn(lourd, "text");
    deposerFichier(DEPOT, lourd);

    expect(
      await screen.findByText("Fichier de transcription trop lourd : 25 Mo maximum."),
    ).toBeInTheDocument();
    expect(lire).not.toHaveBeenCalled();
    expect(analyser).not.toHaveBeenCalled();
  });

  it("pendant la lecture du transcript, le dépôt est occupé : pas de double dépôt", async () => {
    const analyser = vi.spyOn(api, "analyserTranscriptRendezVous");
    renderAvecQuery(bloc);

    const lent = new File(["texte"], "lent.txt", { type: "text/plain" });
    Object.defineProperty(lent, "text", {
      value: () => new Promise<string>(() => {}),
    });
    deposerFichier(DEPOT, lent);

    // Le dépôt est occupé dès AVANT la fin de la lecture : l'orbe le dit,
    // et le bouton, qui garde son nom, est gelé.
    expect(await screen.findByText("Analyse du compte rendu…")).toBeInTheDocument();
    deposerFichier(
      DEPOT,
      new File(["autre"], "autre.txt", { type: "text/plain" }),
    );
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(analyser).not.toHaveBeenCalled();
  });

  it("l'échec de lecture du transcript s'affiche dans l'encart et libère le dépôt", async () => {
    renderAvecQuery(bloc);

    const abime = new File(["x"], "abime.txt", { type: "text/plain" });
    Object.defineProperty(abime, "text", {
      value: () => Promise.reject(new Error("lecture interrompue")),
    });
    deposerFichier(DEPOT, abime);

    expect(
      await screen.findByText("Lecture du fichier de transcription impossible. Redéposez-le."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(DEPOT)).toBeEnabled();
  });
});

/* Une analyse gèle le dépôt des autres cartes, une carte gelée refuse le
   dépôt même si l'événement passe, et une carte ne libère la section que si
   l'occupation lui appartient. */
describe("gel inter-cartes", () => {
  const deuxRdv = [rdv(), rdv({ id: "rdv2", commentaire: null })];

  it("l'analyse d'une carte gèle le dépôt des autres", async () => {
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({ elements: deuxRdv });
    vi.spyOn(api, "analyserAudioRendezVous").mockReturnValue(new Promise(() => {}));
    renderAvecQuery(<RendezVousSection personneId="p1" />);

    const depots = await screen.findAllByLabelText(DEPOT);
    fireEvent.change(depots[0], {
      target: { files: [new File(["a"], "rdv.mp3", { type: "audio/mpeg" })] },
    });
    await screen.findByText("Transcription de l'enregistrement…");
    // Les deux dépôts gardent leur nom : celui qui travaille et
    // celui que la section gèle sont tous deux inactifs.
    expect(depots[0]).toBeDisabled();
    expect(depots[1]).toBeDisabled();
  });

  it("une carte gelée refuse le dépôt, même si l'événement passe", async () => {
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({ elements: deuxRdv });
    const analyser = vi.spyOn(api, "analyserAudioRendezVous").mockReturnValue(new Promise(() => {}));
    renderAvecQuery(<RendezVousSection personneId="p1" />);

    const depots = await screen.findAllByLabelText(DEPOT);
    fireEvent.change(depots[0], {
      target: { files: [new File(["a"], "rdv.mp3", { type: "audio/mpeg" })] },
    });
    await screen.findByText("Transcription de l'enregistrement…");
    fireEvent.change(depots[1], {
      target: { files: [new File(["a"], "rdv2.mp3", { type: "audio/mpeg" })] },
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(analyser).toHaveBeenCalledTimes(1);
  });

  it("après l'analyse complète de la carte 1, la carte 2 se dégèle", async () => {
    vi.spyOn(api, "listerRendezVousPersonne").mockResolvedValue({ elements: deuxRdv });
    vi.spyOn(api, "analyserAudioRendezVous").mockResolvedValue(reponse());
    renderAvecQuery(<RendezVousSection personneId="p1" />);

    const depots = await screen.findAllByLabelText(DEPOT);
    fireEvent.change(depots[0], {
      target: { files: [new File(["a"], "rdv.mp3", { type: "audio/mpeg" })] },
    });

    await waitFor(() => {
      const tous = screen.getAllByLabelText(DEPOT);
      expect(tous).toHaveLength(2);
      for (const d of tous) expect(d).toBeEnabled();
    });
  });

  it("l'occupation n'est libérée que par la carte qui la tient", () => {
    const occupee = { rdvId: "rdv1", type: "analyse" as const };
    // Une autre carte qui se libère ne dégèle pas la section.
    expect(reduireOccupation(occupee, "rdv2", null)).toBe(occupee);
    expect(reduireOccupation(occupee, "rdv1", null)).toBeNull();
    expect(reduireOccupation(null, "rdv2", "analyse")).toEqual({
      rdvId: "rdv2", type: "analyse",
    });
  });
});

describe("recapAnalyse", () => {
  it("accorde les pluriels et tait un patrimoine nul", () => {
    expect(
      recapAnalyse(reponse({ champs_appliques: [], a_confirmer: [], conflits: [], patrimoine_ajoute: 0 })),
    ).toBe("Rendez-vous analysé : 0 champ rempli, 0 à confirmer, 0 conflit.");
  });

  it("le patrimoine est un compteur d'éléments, accordé au singulier comme au pluriel", () => {
    expect(
      recapAnalyse(reponse({ champs_appliques: [], a_confirmer: [], conflits: [], patrimoine_ajoute: 1 })),
    ).toBe("Rendez-vous analysé : 0 champ rempli, 0 à confirmer, 0 conflit, patrimoine : 1 élément ajouté.");
    expect(
      recapAnalyse(reponse({ champs_appliques: [], a_confirmer: [], conflits: [], patrimoine_ajoute: 2 })),
    ).toBe("Rendez-vous analysé : 0 champ rempli, 0 à confirmer, 0 conflit, patrimoine : 2 éléments ajoutés.");
  });
});
