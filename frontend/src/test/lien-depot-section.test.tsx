/**
 * Bloc « Lien de dépôt » de la fiche prospect/client : trois états (vivant,
 * expiré avec mention explicite,
 * jamais créé), le lien vivant affiché EN PERMANENCE avec son bouton
 * Copier (jeton relisible), générer (obtenir ou créer), renouveler
 * (confirmation, seul geste qui révoque), révoquer, et le badge
 * « N pièces reçues » par comparaison de dates.
 *
 * La checklist du référentiel (migration 0147) a SA PROPRE
 * suite (`pieces-demandees-selecteur.test.tsx`) : elle porte ses propres
 * requêtes (référentiel, choix du CGP), bouchonnée ici pour ne mesurer que
 * ce que CE bloc possède encore autour d'elle.
 *
 * PAS DE QUESTIONNAIRE INVESTISSEUR ICI : ce n'est pas le lieu.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { LienDepotSection } from "@/components/crm/LienDepotSection";
import * as apiLienDepot from "@/lib/api-lien-depot";
import type { EtatLienDepot } from "@/lib/api-lien-depot";

/* Sa propre suite couvre son rendu : ici on mesure seulement qu'elle est
   montée, avec le bon personneId. */
vi.mock("@/components/crm/PiecesDemandeesSelecteur", () => ({
  PiecesDemandeesSelecteur: ({ personneId }: { personneId: string }) => (
    <div data-testid="pieces-demandees-selecteur">{personneId}</div>
  ),
}));

/** La bascule vers « Conformité & Documents » : la
 *  navigation appartient à la fiche, la section ne fait que la demander. */
const voirDossier = vi.fn();
const toastErreur = vi.fn();
const toastSucces = vi.fn();

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function etat(surcharges: Partial<EtatLienDepot> = {}): EtatLienDepot {
  return {
    etat: "vivant",
    cree_le: "2026-08-14T09:00:00Z",
    expire_le: "2026-10-13T09:00:00Z",
    ouvert_le: null,
    revocable: true,
    chemin: "/depot/jeton-vivant",
    nb_pieces_recues: 0,
    derniere_piece_le: null,
    ...surcharges,
  };
}

const lienCree = {
  jeton: "jeton-vivant",
  chemin: "/depot/jeton-vivant",
  expire_le: "2026-10-13T09:00:00Z",
};

beforeEach(() => {
  vi.restoreAllMocks();
  toastErreur.mockClear();
  toastSucces.mockClear();
});

describe("les trois états", () => {
  it("jamais créé : le dit et propose de générer", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etat({ etat: "aucun", chemin: null }),
    );
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    expect(await screen.findByText(/Aucun lien de dépôt/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Générer$/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Révoquer/ })).not.toBeInTheDocument();
  });

  it("vivant : dernière ouverture et Révoquer, sans échéance ni Renouveler", async () => {
    /** UN SEUL LIEN PAR CLIENT : le geste de
     *  renouvellement est retiré de l'écran. Ce qui reste : copier, et
     *  révoquer si le lien ne doit plus ouvrir.
     *
     *  AUCUNE ÉCHÉANCE À L'ÉCRAN : « le lien
     *  ne doit jamais expirer, c'est nous qui le révoquons ». Annoncer une
     *  date de mort qui n'arrive pas ferait douter d'un lien encore bon. */
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    expect(await screen.findByText("Jamais ouvert")).toBeInTheDocument();
    expect(screen.queryByText(/Expire le/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Révoquer/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Renouveler/ })).not.toBeInTheDocument();
  });

  it("expiré : la mention est explicite et le geste est de régénérer", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etat({ etat: "expire", expire_le: "2026-08-01T09:00:00Z", revocable: false, chemin: null }),
    );
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    expect(await screen.findByText(/Lien expiré depuis le 01\/08\/2026/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Générer$/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Révoquer/ })).not.toBeInTheDocument();
  });
});

describe("le lien vivant s'affiche en permanence", () => {
  it("montre l'URL complète avec Copier, sans aucun geste préalable", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    const champ = (await screen.findByLabelText(/Lien à transmettre/)) as HTMLInputElement;
    expect(champ.value).toBe(`${window.location.origin}/depot/jeton-vivant`);
    expect(screen.getByRole("button", { name: "Copier le lien" })).toBeInTheDocument();
    // Plus jamais de « clair une seule fois ».
    expect(screen.queryByText(/ne sera plus affiché/)).not.toBeInTheDocument();
  });

  it("copier écrit l'URL complète dans le presse-papier", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    fireEvent.click(await screen.findByRole("button", { name: "Copier le lien" }));

    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/depot/jeton-vivant`),
    );
  });

  it("lien vivant d'avant la migration (chemin nul) : aucun champ à copier", async () => {
    /** UN GESTE, PAS UNE PHRASE. Le jeton
     *  d'un tel lien n'est pas récupérable - la base n'en garde qu'une
     *  empreinte - donc l'écran ne peut ni l'afficher ni le copier. Il ne
     *  l'explique plus en trois lignes : il offre le bouton qui refait un
     *  lien, lequel s'affichera et se copiera normalement.
     *  Ce qui compte reste tenu : aucune adresse fausse n'est proposée à la
     *  copie. */
    const generer = vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat({ chemin: null }));
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    await screen.findByText(/Jamais ouvert|Ouvert le/);
    expect(screen.queryByText(/renouvelez-le/)).toBeNull();
    expect(screen.queryByText(/ne sache le relire/)).toBeNull();
    expect(screen.queryByLabelText(/Lien à transmettre/)).not.toBeInTheDocument();

    // Le geste qui répare, et lui seul : il REMPLACE le lien mort, sans
    // quoi `obtenir_ou_creer` rendrait le même illisible.
    fireEvent.click(screen.getByRole("button", { name: /Générer un nouveau lien/ }));
    await waitFor(() => expect(generer).toHaveBeenCalledWith("p1", { renouveler: true }));
  });
});

describe("générer", () => {
  it("jamais créé : générer appelle l'API sans confirmation et recharge l'état", async () => {
    const lireEtat = vi
      .spyOn(apiLienDepot, "etatLienDepot")
      .mockResolvedValue(etat({ etat: "aucun", chemin: null }));
    const generer = vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    fireEvent.click(await screen.findByRole("button", { name: /^Générer$/ }));

    await waitFor(() => expect(generer).toHaveBeenCalledWith("p1", { renouveler: false }));
    // L'invalidation refetch l'état : c'est lui qui porte le lien affiché.
    await waitFor(() => expect(lireEtat.mock.calls.length).toBeGreaterThan(1));
  });

  it("vivant : aucun geste de l'écran ne remplace un lien qui vit", async () => {
    /** ANTI-RÉGRESSION : un lien vivant ne propose que la copie et la
     *  révocation ; rien ne
     *  peut fabriquer un second lien dans le dos du client qui a déjà
     *  reçu le premier. */
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    const generer = vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    await screen.findByText(/Jamais ouvert|Ouvert le/);
    expect(screen.queryByRole("button", { name: /Renouveler/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Générer/ })).not.toBeInTheDocument();
    expect(generer).not.toHaveBeenCalled();
  });
});

describe("révoquer", () => {
  it("demande confirmation puis appelle l'API et recharge l'état", async () => {
    const lireEtat = vi
      .spyOn(apiLienDepot, "etatLienDepot")
      .mockResolvedValue(etat());
    const revoquer = vi.spyOn(apiLienDepot, "revoquerLienDepot").mockResolvedValue(undefined);
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    fireEvent.click(await screen.findByRole("button", { name: /Révoquer/ }));
    expect(revoquer).not.toHaveBeenCalled();

    await screen.findByRole("alertdialog");
    fireEvent.click(screen.getByRole("button", { name: /^Révoquer$/ }));

    await waitFor(() => expect(revoquer).toHaveBeenCalledWith("p1"));
    // L'invalidation refetch l'état : le bloc reflète la révocation.
    await waitFor(() => expect(lireEtat.mock.calls.length).toBeGreaterThan(1));
  });
});

describe("badge « N pièces reçues »", () => {
  it("s'allume quand une pièce est arrivée après la visite précédente", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etat({ nb_pieces_recues: 2, derniere_piece_le: "2026-08-14T10:00:00Z" }),
    );
    renderAvecQuery(
      <LienDepotSection
        personneId="p1"
        visitePrecedente="2026-08-14T09:00:00Z"
        onVoirDossier={voirDossier}
      />,
    );

    expect(await screen.findByText("2 pièces reçues")).toBeInTheDocument();
  });

  it("reste éteint quand rien n'est arrivé depuis la visite précédente", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etat({ nb_pieces_recues: 2, derniere_piece_le: "2026-08-14T08:00:00Z" }),
    );
    renderAvecQuery(
      <LienDepotSection
        personneId="p1"
        visitePrecedente="2026-08-14T09:00:00Z"
        onVoirDossier={voirDossier}
      />,
    );

    await screen.findByText(/Jamais ouvert|Ouvert le/);
    expect(screen.queryByText("2 pièces reçues")).not.toBeInTheDocument();
  });
});

describe("pièces à déposer et accès au dossier", () => {
  it("monte la checklist du référentiel, pour la bonne personne", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    renderAvecQuery(
      <LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />,
    );

    expect(await screen.findByTestId("pieces-demandees-selecteur")).toHaveTextContent("p1");
  });

  it("dit que le dossier est complet quand des pièces sont arrivées et que rien ne manque", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etat({ pieces_manquantes: [], nb_pieces_recues: 3 }),
    );
    renderAvecQuery(
      <LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />,
    );

    expect(
      await screen.findByText("Toutes les pièces demandées sont au dossier."),
    ).toBeInTheDocument();
  });

  it("ne conclut rien quand le back ne sert pas la liste des manquantes", async () => {
    /** Champ absent = « on ne sait pas ». Afficher « tout est là » sur une
     *  absence serait un mensonge, pas un défaut d'affichage. */
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(
      etat({ nb_pieces_recues: 3 }),
    );
    renderAvecQuery(
      <LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />,
    );

    await screen.findByText(/Jamais ouvert|Ouvert le/);
    expect(screen.queryByText(/Toutes les pièces demandées/)).toBeNull();
  });

  it("le lien vers le dossier bascule la fiche, il ne navigue pas seul", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    renderAvecQuery(
      <LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />,
    );

    // Bouton en tête de carte, pas un lien souligné en pied, après la liste
    // des pièces.
    fireEvent.click(await screen.findByRole("button", { name: /Pièces du dossier/ }));
    expect(voirDossier).toHaveBeenCalled();
  });

  it("ne porte plus le questionnaire investisseur (ce n'est pas le lieu)", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    renderAvecQuery(
      <LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />,
    );

    await screen.findByText(/Jamais ouvert|Ouvert le/);
    expect(screen.queryByText(/Questionnaires investisseur/)).toBeNull();
  });
});

describe("envoyer le lien par mail", () => {
  const mail = {
    personne_id: "p1",
    destinataires: ["julien.petit@exemple.test"],
    sujet: "Les documents de votre dossier",
    corps: "Bonjour Julien,\n\nIdentité et famille\n- Votre pièce d'identité\n\nVous pouvez les déposer en toute sécurité ici : https://cabinet.test/depot/jeton-vivant",
    url: "https://cabinet.test/depot/jeton-vivant",
  };

  it("le bouton ouvre le mail prérempli : destinataire, sujet, pièces par rubrique, lien", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    const preparer = vi.spyOn(apiLienDepot, "mailLienDepot").mockResolvedValue(mail);
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);

    fireEvent.click(await screen.findByRole("button", { name: /Envoyer par mail/ }));
    expect(preparer).toHaveBeenCalledWith("p1");
    expect(await screen.findByDisplayValue("Les documents de votre dossier")).toBeInTheDocument();
    expect(screen.getByText("julien.petit@exemple.test")).toBeInTheDocument();
    const corps = screen.getByLabelText("Message") as HTMLTextAreaElement;
    expect(corps.value).toContain("Identité et famille");
    expect(corps.value).toContain("https://cabinet.test/depot/jeton-vivant");
    expect(screen.getByRole("button", { name: /Envoyer$/ })).toBeEnabled();
  });

  it("sans lien vivant, pas de bouton mail", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat({ etat: "aucun", chemin: null }));
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);
    await screen.findByText(/Aucun lien de dépôt/);
    expect(screen.queryByRole("button", { name: /Envoyer par mail/ })).toBeNull();
  });

  it("un refus du serveur se lit dans la carte", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etat());
    vi.spyOn(apiLienDepot, "mailLienDepot").mockRejectedValue(new Error("Aucun lien de dépôt actif à envoyer"));
    renderAvecQuery(<LienDepotSection personneId="p1" visitePrecedente={null} onVoirDossier={voirDossier} />);
    fireEvent.click(await screen.findByRole("button", { name: /Envoyer par mail/ }));
    await waitFor(() => expect(screen.getByText(/mail n'a pas pu être préparé|Aucun lien de dépôt actif/)).toBeInTheDocument());
  });
});
