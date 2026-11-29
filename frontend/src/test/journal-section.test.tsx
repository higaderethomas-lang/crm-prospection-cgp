/**
 * Timeline unifiée de la fiche. Sobre par design :
 * une liste verticale datée, pas de graphique.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { JournalSection } from "@/components/crm/JournalSection";
import * as apiLienDepot from "@/lib/api-lien-depot";

const lister = vi.fn();
const lireMail = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    listerJournal: (id: string, params: unknown) => lister(id, params),
    lireMailJournal: (personneId: string, mailId: string) =>
      lireMail(personneId, mailId),
  };
});

const LIGNE_MAIL = {
  id: "e1", type: "email_envoye", date: "2026-08-12T09:00:00Z",
  libelle:
    "Mail envoyé · Confirmation de rendez-vous : Anne CHEVALIER et Marie DUPONT - Bilan patrimonial",
  auteur: "Marie DUPONT",
};

function afficher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <JournalSection personneId="p1" />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  lister.mockReset();
  lireMail.mockReset();
  // La section porte aussi les DEUX encarts de relance proposée, qui
  // interrogent le serveur au montage. Aucun test d'ici ne les
  // juge : hors proposition, tout est nul et l'encart ne se rend pas.
  vi.spyOn(apiLienDepot, "etatRelanceProposee").mockResolvedValue({
    proposee: false,
    jours: null,
    lien_cree_le: null,
    destinataire: null,
    sujet: null,
    corps: null,
  });
  vi.spyOn(apiLienDepot, "etatRelanceApresRdv").mockResolvedValue({
    proposee: false,
    jours: null,
    rendez_vous_id: null,
    rendez_vous_le: null,
    destinataire: null,
    sujet: null,
    corps: null,
  });
});

describe("JournalSection", () => {
  it("affiche chaque entrée avec son libellé, sa date et son auteur", async () => {
    lister.mockResolvedValue({
      elements: [
        { id: "e1", type: "interaction", date: "2026-08-12T09:00:00Z", libelle: "Rappelé.", auteur: "Marie Dupont" },
        { id: "e2", type: "signature", date: "2026-08-10T00:00:00Z", libelle: "Signature · Contrat X", auteur: "Marie Dupont" },
      ],
      total: 2, page: 1, par_page: 25,
    });
    afficher();
    expect(await screen.findByText("Rappelé.")).toBeInTheDocument();
    expect(screen.getByText("Signature · Contrat X")).toBeInTheDocument();
    expect(screen.getAllByText(/Marie Dupont/).length).toBe(2);
  });

  // Carnet de bord : les pièces du dossier entrent au journal.
  it("rend les pièces déposées et les pièces refusées", async () => {
    lister.mockResolvedValue({
      elements: [
        { id: "e1", type: "verdict_piece", date: "2026-08-12T10:00:00Z", libelle: "Pièce refusée : Carte d'identité expirée le 14/02/2020.", auteur: null },
        { id: "e2", type: "piece_deposee", date: "2026-08-12T09:00:00Z", libelle: "Pièce déposée : Pièce d'identité (cni.pdf)", auteur: "le client" },
      ],
      total: 2, page: 1, par_page: 25,
    });
    afficher();
    expect(await screen.findByText(/Pièce refusée : Carte d'identité expirée/)).toBeInTheDocument();
    expect(screen.getByText("Pièce déposée : Pièce d'identité (cni.pdf)")).toBeInTheDocument();
    expect(screen.getByText(/le client/)).toBeInTheDocument();
  });

  it("rend les mails automatiques partis", async () => {
    lister.mockResolvedValue({
      elements: [LIGNE_MAIL], total: 1, page: 1, par_page: 25,
    });
    afficher();
    expect(await screen.findByText(/Mail envoyé · Confirmation de rendez-vous/)).toBeInTheDocument();
  });

  it("rend le lien de dépôt remis au client", async () => {
    lister.mockResolvedValue({
      elements: [
        { id: "e1", type: "lien_depot", date: "2026-08-12T09:00:00Z", libelle: "Lien de dépôt créé", auteur: "Marie DUPONT" },
      ],
      total: 1, page: 1, par_page: 25,
    });
    afficher();
    expect(await screen.findByText("Lien de dépôt créé")).toBeInTheDocument();
  });

  it("dit qui a planifié un rendez-vous, et rien quand on ne le sait pas", async () => {
    lister.mockResolvedValue({
      elements: [
        { id: "e1", type: "rdv", date: "2026-10-23T00:00:00Z", libelle: "Rendez-vous R-1 · Présentation du cabinet (planifié)", auteur: "Carole WOOD" },
        { id: "e2", type: "rdv", date: "2026-09-01T00:00:00Z", libelle: "Rendez-vous R1 · Stratégie d'investissement (planifié)", auteur: null },
      ],
      total: 2, page: 1, par_page: 25,
    });
    afficher();
    const pose = await screen.findByText("Rendez-vous R-1 · Présentation du cabinet (planifié)");
    expect(pose.nextElementSibling?.textContent).toMatch(/ · Carole WOOD$/);
    const ancien = screen.getByText("Rendez-vous R1 · Stratégie d'investissement (planifié)");
    expect(ancien.nextElementSibling?.textContent).not.toContain("·");
  });

  it("affiche un message vide sans activité", async () => {
    lister.mockResolvedValue({ elements: [], total: 0, page: 1, par_page: 25 });
    afficher();
    expect(await screen.findByText(/Aucune activité/)).toBeInTheDocument();
  });

  /* Pas de titre « Journal » sous
     l'entrée « Journal » du menu ; pas de « 1 résultat » sous une
     liste d'un élément (le compteur ne vient qu'avec la pagination). */
  it("ne redit pas « Journal » et ne compte pas une liste qui tient sur une page", async () => {
    lister.mockResolvedValue({ elements: [LIGNE_MAIL], total: 1, page: 1, par_page: 25 });
    afficher();
    await screen.findByText(/Mail envoyé · Confirmation de rendez-vous/);
    expect(screen.queryByText("Journal")).toBeNull();
    expect(screen.queryByText(/résultat/)).toBeNull();
    expect(screen.getByRole("button", { name: /Exporter/ })).toBeInTheDocument();
  });

  it("garde le compteur quand la liste pagine", async () => {
    lister.mockResolvedValue({ elements: [LIGNE_MAIL], total: 60, page: 1, par_page: 25 });
    afficher();
    expect(await screen.findByText("1-25 sur 60")).toBeInTheDocument();
  });

  it("l'état vide dit ce qui remplira le journal", async () => {
    lister.mockResolvedValue({ elements: [], total: 0, page: 1, par_page: 25 });
    afficher();
    expect(await screen.findByText(/s'y inscrivent d'eux-mêmes/)).toBeInTheDocument();
  });

  it("interroge la bonne personne", () => {
    lister.mockResolvedValue({ elements: [], total: 0, page: 1, par_page: 25 });
    afficher();
    expect(lister).toHaveBeenCalledWith("p1", expect.objectContaining({ page: 1 }));
  });

  // Le backend normalise les entrées sans horaire
  // réel (rdv, signature, evenement_affaire) à T00:00:00Z minuit UTC. Un
  // rendu qui passe par `new Date(entree.date).toLocaleDateString(...)`
  // affiche le 12 pour un visiteur à l'ouest de l'UTC, jamais pour un
  // visiteur français : ce test échoue dans un fuseau ouest, pas en France.
  // Interaction et changement_etape portent
  // un vrai horodatage. Le jour affiché est celui vécu par l'utilisateur en
  // heure locale, pas le préfixe de la chaîne UTC : une interaction saisie à
  // 00h30 à Paris (22h30 UTC la veille) s'affiche au jour de la saisie.
  it("affiche le jour local vécu pour une entrée horodatée", async () => {
    const fuseauOriginal = process.env.TZ;
    process.env.TZ = "Europe/Paris";
    try {
      lister.mockResolvedValue({
        elements: [
          { id: "e1", type: "interaction", date: "2026-08-13T22:30:00Z", libelle: "Note de nuit.", auteur: null },
        ],
        total: 1, page: 1, par_page: 25,
      });
      afficher();
      expect(await screen.findByText(/14\/08\/2026/)).toBeInTheDocument();
      expect(screen.queryByText(/13\/08\/2026/)).not.toBeInTheDocument();
    } finally {
      process.env.TZ = fuseauOriginal;
    }
  });

  it("affiche le bon jour calendaire quel que soit le fuseau du visiteur", async () => {
    const fuseauOriginal = process.env.TZ;
    process.env.TZ = "America/Los_Angeles";
    try {
      lister.mockResolvedValue({
        elements: [
          { id: "e1", type: "signature", date: "2026-08-13T00:00:00Z", libelle: "Signature · Contrat X", auteur: null },
        ],
        total: 1, page: 1, par_page: 25,
      });
      afficher();
      expect(await screen.findByText(/13\/08\/2026/)).toBeInTheDocument();
      expect(screen.queryByText(/12\/08\/2026/)).not.toBeInTheDocument();
    } finally {
      process.env.TZ = fuseauOriginal;
    }
  });
});

/**
 * Un clic sur le mail en montre le détail. Le motif est le contrôle d'un conseiller et la reprise
 * d'un dossier quand il quitte le réseau.
 */
describe("JournalSection, détail d'un mail envoyé", () => {
  const CORPS = "Bonjour Anne,\n\nVoici les documents.\n\nBien à vous.";

  it("la ligne d'un mail s'ouvre et montre l'objet, le destinataire et le corps", async () => {
    lister.mockResolvedValue({ elements: [LIGNE_MAIL], total: 1, page: 1, par_page: 25 });
    lireMail.mockResolvedValue({
      id: "e1", sujet: "Anne CHEVALIER et Marie DUPONT - Bilan patrimonial",
      corps: CORPS, destinataire: "anne.chevalier@exemple.fr",
    });
    afficher();

    fireEvent.click(await screen.findByRole("button", { name: /Mail envoyé/ }));

    // Recherche sur un fragment : le normaliseur de testing-library écrase
    // les sauts de ligne, or ce sont eux la mise en forme du mail. Le corps
    // exact se vérifie sur textContent.
    const corpsRendu = await screen.findByText(/Voici les documents\./);
    expect(corpsRendu.textContent).toBe(CORPS);
    expect(screen.getByText("anne.chevalier@exemple.fr")).toBeInTheDocument();
    expect(lireMail).toHaveBeenCalledWith("p1", "e1");
  });

  it("le corps du mail reste du TEXTE, jamais du HTML rendu", async () => {
    // Un mail porte ce que le CGP y a écrit : l'injecter en
    // dangerouslySetInnerHTML ferait exécuter le contenu d'un dossier.
    lister.mockResolvedValue({ elements: [LIGNE_MAIL], total: 1, page: 1, par_page: 25 });
    const corpsPiege = "<b>gras</b> <img src=x onerror=alert(1)>";
    lireMail.mockResolvedValue({
      id: "e1", sujet: "Objet", corps: corpsPiege, destinataire: "a@b.fr",
    });
    afficher();

    fireEvent.click(await screen.findByRole("button", { name: /Mail envoyé/ }));

    expect(await screen.findByText(corpsPiege)).toBeInTheDocument();
    expect(document.querySelector("b")).toBeNull();
    expect(document.querySelector("img")).toBeNull();
  });

  it("aucun corps de mail n'est chargé tant qu'on n'a pas cliqué", async () => {
    lister.mockResolvedValue({ elements: [LIGNE_MAIL], total: 1, page: 1, par_page: 25 });
    afficher();

    await screen.findByText(/Mail envoyé · Confirmation de rendez-vous/);
    expect(lireMail).not.toHaveBeenCalled();
  });

  it("les autres lignes du journal ne sont pas cliquables", async () => {
    lister.mockResolvedValue({
      elements: [
        { id: "e2", type: "interaction", date: "2026-08-12T09:00:00Z", libelle: "Rappelé.", auteur: null },
      ],
      total: 1, page: 1, par_page: 25,
    });
    afficher();

    await screen.findByText("Rappelé.");
    expect(screen.queryByRole("button", { name: /Rappelé/ })).toBeNull();
  });
});
