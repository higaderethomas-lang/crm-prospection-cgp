/**
 * Bouton « Préparer le mail » des modales de RDV : désactivé avec motif tant que
 * la date ou l'email manquent, aperçu éditable, ENVOI depuis la boîte Gmail du
 * CGP et copie dans le presse-papier.
 *
 * Envoi réel : le bouton principal est « Envoyer », plus « Ouvrir dans la
 * messagerie ». Le mailto: n'est plus le chemin normal, il ne reste qu'en REPLI
 * sur un 409 `boite_non_connectee`.
 *
 * Aucun texte de mail ici : le modèle effectif de l'étape et la signature
 * effective viennent de `GET /reglages/mails-rdv`. L'objet porte en plus
 * l'identité du CGP connecté (/moi). Seuls les modèles qui portent l'ancre du
 * lien touchent au lien de dépôt.
 *
 * Portail de dépôt : la préparation RÉUTILISE le lien vivant (GET d'état) et n'en
 * crée un que s'il n'y en a aucun ; si la lecture et la création échouent, le
 * mail se prépare sans lien avec un avertissement discret : jamais un mail
 * bloqué.
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PreparerMailRdv } from "@/components/crm/PreparerMailRdv";
import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import { ReporterRdvModal } from "@/components/crm/ReporterRdvModal";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiConformite from "@/lib/api-conformite";
import * as apiLienDepot from "@/lib/api-lien-depot";
import * as apiMails from "@/lib/api-mails";
import { ApiError } from "@/lib/api-core";
import type { Moi } from "@/lib/api";
import type { ReglagesMailsRdv } from "@/lib/api-reglages";
import type { Lead, Prospect } from "@/lib/api-types";
import { poserUneDate } from "./aide-selecteur-date";

/** CGP connecté servi par le mock de useMoi ; chaque test peut le muter
 *  (téléphone absent, profil pas encore chargé). */
let moiConnecte: Moi | undefined;

vi.mock("@/hooks/useMoi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useMoi")>()),
  useMoi: () => ({ data: moiConnecte }),
}));

/** Modèles et signature effectifs servis par le back. Mockés au
 *  niveau du hook comme /moi : la modale les lit en cache, elle ne
 *  déclenche pas de fetch à l'ouverture. */
let reglagesMails: ReglagesMailsRdv | undefined;

vi.mock("@/hooks/useReglages", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useReglages")>()),
  useReglagesMailsRdv: () => ({ data: reglagesMails }),
}));

/** Ce que le back sert quand le CGP n'a rien personnalisé : les textes du
 *  PROCESS DE VENTE, réduits ici à ce que ces tests observent (les textes
 *  eux-mêmes sont figés côté back). */
function reglagesParDefaut(): ReglagesMailsRdv {
  const modele = (cle: string, objet: string, corps: string) => ({
    cle, libelle: objet, objet, corps, personnalise: false, maj_le: null,
  });
  const lien = "Vous pouvez déposer vos documents en toute sécurité ici : {lien_depot}\n\n";
  return {
    signature: {
      texte: "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier\n06 12 34 56 78",
      personnalisee: false,
      html: "Wilfrid BOUVIER<br>Gérant privé - Cabinet Garnier<br>06 12 34 56 78",
      structuree: null,
      mentions_cabinet: "",
    },
    variables: [],
    modeles: [
      modele("r_moins_1", "Présentation accompagnement patrimonial",
        "{bonjour_prenom}\n\nÉchange du {date}.\n\n{signature}"),
      modele("r0", "Bilan patrimonial",
        `{bonjour_prenom}\n\nÉchange du {date}.\n\n${lien}{signature}`),
      modele("r1", "Préconisation d'investissement",
        "{bonjour_prenom}\n\nRDV du {date}.\n\n{signature}"),
      modele("r2", "Mise en place des préconisations",
        "{bonjour_prenom}\n\nRDV du {date}.\n\n{signature}"),
      modele("r_sign", "Souscriptions des contrats",
        `{bonjour_prenom}\n\nRDV du {date}.\n\n${lien}{signature}`),
      modele("rappel_veille", "Rappel de notre rendez-vous",
        "{bonjour_prenom}\n\nDemain, le {date}.\n\n{signature}"),
    ],
  };
}

function cgpConnecte(surcharges: Partial<Moi> = {}): Moi {
  return {
    id: "cgp-1",
    email: "w.bouvier@exemple.fr",
    nom: "Bouvier",
    prenom: "Wilfrid",
    role_global: null,
    telephone: "06 12 34 56 78",
    ...surcharges,
  };
}

const propsBase = {
  personneId: "p1",
  email: "l.martin@exemple.fr",
  prenom: "Luc",
  nom: "Martin",
  dateRdv: "2026-08-20",
  etape: "r0" as const,
};

const lienCree = {
  jeton: "jeton-x",
  chemin: "/depot/jeton-x",
  expire_le: "2026-10-13T09:00:00Z",
};

function etatSansLien(): apiLienDepot.EtatLienDepot {
  return {
    etat: "aucun",
    cree_le: null,
    expire_le: null,
    ouvert_le: null,
    revocable: false,
    chemin: null,
    nb_pieces_recues: 0,
    derniere_piece_le: null,
  };
}

function etatVivant(chemin = "/depot/jeton-vivant"): apiLienDepot.EtatLienDepot {
  return {
    ...etatSansLien(),
    etat: "vivant",
    cree_le: "2026-08-14T09:00:00Z",
    expire_le: "2026-10-13T09:00:00Z",
    revocable: true,
    chemin,
  };
}

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  // Les liens « Ouvrir les Réglages » de la modale sont des `<Link>` (navigation
  // interne) : il leur faut un routeur autour.
  return {
    ...render(
      <MemoryRouter>
        <QueryClientProvider client={client}>{ui}</QueryClientProvider>
      </MemoryRouter>,
    ),
    client,
  };
}

const mailEnvoye = {
  id: "trace-1",
  destinataire: "l.martin@exemple.fr",
  sujet: "Sujet",
  envoye_le: "2026-08-17T10:00:00Z",
};

beforeEach(() => {
  vi.restoreAllMocks();
  moiConnecte = cgpConnecte();
  reglagesMails = reglagesParDefaut();
  // Poser une date dans les modales de RDV ouvre le sélecteur, qui monte la
  // grille d'agenda et interroge les créneaux Google semaine par semaine.
  // Aucun test d'ici ne juge cette grille : boîte déclarée non connectée,
  // elle reste repliée.
  vi.spyOn(apiAgenda, "lireCreneaux").mockResolvedValue({
    disponible: false,
    motif: "boite_non_connectee",
    jours: [],
  });
  // Les rappels de conformité viennent du serveur : doublés vides, le repli local
  // sert et les assertions existantes tiennent.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
});

describe("PreparerMailRdv", () => {
  it("la ligne de rappel de conformité vient du serveur", async () => {
    /* La copie locale n'est plus que le repli du premier rendu : quand le
       serveur répond, c'est SA ligne qui s'affiche - c'est ce qui rend la
       divergence d'antan impossible au-delà d'une requête. */
    vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({
      lignes: { r0: "Ligne servie par le serveur" },
    });
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    expect(
      await screen.findByText("Ligne servie par le serveur"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/DER \+ RLAB1/)).not.toBeInTheDocument();
  });

  it("sans réponse encore arrivée, le repli local tient la ligne", () => {
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    expect(screen.getByText("À faire signer suite au RDV : DER")).toBeInTheDocument();
    // Le client ne signe pas le contrôle LCB-FT.
    expect(screen.queryByText(/RLAB/)).toBeNull();
  });

  it("désactive le bouton et donne le motif quand la personne n'a pas d'email", () => {
    renderAvecQuery(<PreparerMailRdv {...propsBase} email={null} />);
    expect(screen.getByRole("button", { name: /Préparer le mail/ })).toBeDisabled();
    expect(screen.getByText("Aucun email.")).toBeInTheDocument();
  });

  it("désactive le bouton et donne le motif tant que la date n'est pas choisie", () => {
    renderAvecQuery(<PreparerMailRdv {...propsBase} dateRdv="" />);
    expect(screen.getByRole("button", { name: /Préparer le mail/ })).toBeDisabled();
    expect(screen.getByText("Date du RDV requise.")).toBeInTheDocument();
  });

  it("désactive le bouton tant que le profil du CGP (/moi) n'est pas chargé", () => {
    moiConnecte = undefined;
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    expect(screen.getByRole("button", { name: /Préparer le mail/ })).toBeDisabled();
    expect(screen.getByText("Chargement…")).toBeInTheDocument();
  });

  it("ouvre un aperçu prérempli et éditable, envoyé tel qu'édité", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatSansLien());
    vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue(mailEnvoye);
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    expect(await screen.findByText("l.martin@exemple.fr")).toBeInTheDocument();
    const sujet = screen.getByLabelText("Sujet") as HTMLInputElement;
    expect(sujet.value).toBe("Luc MARTIN et Wilfrid BOUVIER - Bilan patrimonial");
    const corps = screen.getByLabelText("Message") as HTMLTextAreaElement;
    expect(corps.value).toContain("Bonjour Luc,");
    expect(corps.value).toContain("20 août 2026");

    // L'édition est ce qui part : le back ne recompose rien.
    fireEvent.change(sujet, { target: { value: "Sujet modifié" } });
    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));
    await waitFor(() => expect(envoi).toHaveBeenCalled());
    expect(envoi.mock.calls[0][1].sujet).toBe("Sujet modifié");
  });

  it("laisse la variable de signature, sans phrase qui l'explique", async () => {
    /** Le CGP relit SA phrase, pas quinze lignes de mentions légales. La
     *  variable ne devient du texte qu'à l'envoi, côté serveur. Aucune
     *  ligne grise ne l'explique. */
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    expect(corps.value.endsWith("{signature}")).toBe(true);
    expect(corps.value).not.toContain("Gérant privé - Cabinet Garnier");
    expect(screen.queryByText(/remplacée à l'envoi par la signature/)).toBeNull();
  });

  // Ce que le CGP a écrit dans ses Réglages est ce que la modale lui propose.
  // Sans cette lecture, la modale re-fabriquerait un texte à elle et le client
  // recevrait deux mails différents selon le canal.
  it("affiche le modèle ET la signature personnalisés du CGP", async () => {
    reglagesMails = reglagesParDefaut();
    reglagesMails.signature = {
      texte: "Wilfrid\nAssocié fondateur", personnalisee: true,
      html: "Wilfrid<br>Associé fondateur", structuree: null,
      mentions_cabinet: "",
    };
    reglagesMails.modeles = reglagesMails.modeles.map((m) =>
      m.cle === "r0"
        ? {
            ...m,
            objet: "Notre premier échange",
            corps: "{bonjour_prenom}\n\nÀ ma façon, le {date}.\n\n{signature}",
            personnalise: true,
          }
        : m,
    );
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    const sujet = (await screen.findByLabelText("Sujet")) as HTMLInputElement;
    expect(sujet.value).toBe("Luc MARTIN et Wilfrid BOUVIER - Notre premier échange");
    const corps = screen.getByLabelText("Message") as HTMLTextAreaElement;
    expect(corps.value).toBe(
      "Bonjour Luc,\n\nÀ ma façon, le 20 août 2026.\n\n{signature}",
    );
  });

  it("désactive le bouton tant que les modèles ne sont pas chargés", () => {
    reglagesMails = undefined;
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    expect(screen.getByRole("button", { name: /Préparer le mail/ })).toBeDisabled();
    expect(screen.getByText("Chargement…")).toBeInTheDocument();
  });

  it("réutilise le lien vivant sans en créer un", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    const generer = vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    expect(corps.value).toContain(`${window.location.origin}/depot/jeton-vivant`);
    // Composer un mail ne crée ni ne révoque plus jamais un lien vivant.
    expect(generer).not.toHaveBeenCalled();
    expect(screen.queryByText(/sans lien/)).not.toBeInTheDocument();
  });

  it("sans lien vivant : en crée un et l'insère dans le corps", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatSansLien());
    const generer = vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    expect(generer).toHaveBeenCalledWith("p1", {});
    expect(corps.value).toContain(`${window.location.origin}/depot/jeton-x`);
    expect(screen.queryByText(/sans lien/)).not.toBeInTheDocument();
  });

  // Seules certaines étapes réclament des pièces. Préparer un mail R1 ne touche
  // plus au lien de dépôt : ni lecture, ni création par effet de bord, ni
  // avertissement.
  it("étape sans pièces (r1) : ne touche pas au lien de dépôt", async () => {
    const lire = vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    const generer = vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);
    renderAvecQuery(<PreparerMailRdv {...propsBase} etape="r1" />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    expect(corps.value).not.toContain("/depot/");
    expect(lire).not.toHaveBeenCalled();
    expect(generer).not.toHaveBeenCalled();
    expect(screen.queryByText(/sans lien de dépôt/)).not.toBeInTheDocument();
  });

  it("double-clic pendant la préparation : un seul parcours, bouton occupé de bout en bout", async () => {
    // La phase de lecture du lien (etatLienDepot) est couverte par l'état
    // occupé : sinon deux clics = deux flux, deux liens possibles.
    let resoudre: ((etat: apiLienDepot.EtatLienDepot) => void) | undefined;
    const lire = vi
      .spyOn(apiLienDepot, "etatLienDepot")
      .mockImplementation(
        () => new Promise((res) => { resoudre = res; }),
      );
    const generer = vi
      .spyOn(apiLienDepot, "genererLienDepot")
      .mockResolvedValue(lienCree);
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    const bouton = screen.getByRole("button", { name: /Préparer le mail/ });
    fireEvent.click(bouton);
    await waitFor(() => expect(bouton).toBeDisabled());
    fireEvent.click(bouton);
    resoudre!(etatVivant());
    await screen.findByLabelText("Message");
    expect(lire).toHaveBeenCalledTimes(1);
    expect(generer).not.toHaveBeenCalled();
    expect(bouton).not.toBeDisabled();
  });

  it("échec de la lecture et de la création : le mail se prépare sans lien, avec un avertissement discret", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockRejectedValue(new Error("panne"));
    vi.spyOn(apiLienDepot, "genererLienDepot").mockRejectedValue(new Error("panne"));
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    expect(corps.value).toContain("Bonjour Luc,");
    expect(corps.value).not.toContain("/depot/");
    expect(screen.getByText(/sans lien de dépôt/)).toBeInTheDocument();
  });

  // Rappel de conformité par étape CIBLE du RDV : ligne purement informative sous
  // le bouton, aucun lien avec le module conformité. R-1 : rien à signer après
  // une simple prise de contact.
  it("affiche le rappel de conformité de l'étape cible", () => {
    const rappels = {
      r0: "À faire signer suite au RDV : DER",
      r1: "À faire signer suite au RDV : bilan patrimonial",
    } as const;
    for (const [etape, rappel] of Object.entries(rappels)) {
      const { unmount } = renderAvecQuery(
        <PreparerMailRdv {...propsBase} etape={etape as keyof typeof rappels} />,
      );
      expect(screen.getByText(rappel)).toBeInTheDocument();
      unmount();
    }
  });

  it("r_moins_1 : aucun rappel de conformité", () => {
    renderAvecQuery(<PreparerMailRdv {...propsBase} etape="r_moins_1" />);
    expect(screen.queryByText(/faire signer|Signature client/)).not.toBeInTheDocument();
  });

  it("mail long : n'avertit plus que sur le repli mailto:", async () => {
    // Au-delà de ~1800 caractères d'URL encodée, certains clients mail
    // tronquent ou refusent le mailto. Avec l'envoi direct, la limite ne concerne
    // QUE le repli : l'avertir sur le chemin normal serait un faux signal, le
    // POST n'a pas de budget d'URL.
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    vi.spyOn(apiMails, "envoyerMail").mockRejectedValue(
      new ApiError(409, "boite_non_connectee", "Votre boîte Gmail n'est pas connectée."),
    );
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;

    fireEvent.change(corps, { target: { value: "é".repeat(700) } });
    // Chemin normal (envoi direct) : la longueur n'est pas un problème.
    expect(screen.queryByText(/Mail long/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));
    // Aucun avertissement. Le repli mailto:, lui, reste offert : on n'avertit
    // plus, on ne bloque toujours pas.
    expect(
      await screen.findByRole("link", { name: /Ouvrir dans la messagerie/ }),
    ).toHaveAttribute("href");
    expect(screen.queryByText(/Mail long/)).toBeNull();
  });

  it("envoie depuis la boîte du CGP, ferme la modale et invalide le journal", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue(mailEnvoye);
    const { client } = renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    const invalider = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() => expect(envoi).toHaveBeenCalledTimes(1));
    expect(envoi.mock.calls[0][0]).toBe("p1");
    expect(envoi.mock.calls[0][1]).toEqual({
      destinataire: "l.martin@exemple.fr",
      sujet: "Luc MARTIN et Wilfrid BOUVIER - Bilan patrimonial",
      corps: corps.value,
    });
    // Pas de toast de confirmation : la modale se ferme, c'est le signal que le
    // mail est parti.
    await waitFor(() =>
      expect(screen.queryByLabelText("Message")).not.toBeInTheDocument(),
    );
    // La trace posée par le back est une source du journal.
    expect(
      invalider.mock.calls.map(([filtre]) =>
        JSON.stringify((filtre as { queryKey?: unknown })?.queryKey),
      ),
    ).toContain(JSON.stringify(["crm", "journal", "p1"]));
  });

  it("boîte non connectée : message du serveur, lien Réglages et repli mailto:", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    vi.spyOn(apiMails, "envoyerMail").mockRejectedValue(
      new ApiError(
        409,
        "boite_non_connectee",
        "Votre boîte Gmail n'est pas connectée. Connectez-la dans les Réglages.",
      ),
    );
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    await screen.findByLabelText("Message");

    // Avant l'échec : aucun repli, l'envoi direct est le seul chemin.
    expect(
      screen.queryByRole("link", { name: /Ouvrir dans la messagerie/ }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    expect(
      await screen.findByText(/n'est pas connectée/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ouvrir les Réglages/ })).toHaveAttribute(
      "href",
      // L'onglet ET la rubrique sont NOMMÉS : la boîte d'envoi vit dans l'onglet
      // Mails, rubrique Boîte d'envoi Gmail, et sans les deux la page retombe sur
      // la mauvaise carte (Radix ne monte pas l'onglet inactif, le rail retombe
      // sur la première rubrique de l'onglet).
      "/reglages?section=mails&rubrique=boite-gmail",
    );
    const repli = screen.getByRole("link", { name: /Ouvrir dans la messagerie/ });
    expect(repli.getAttribute("href")).toContain("mailto:");
    // La modale reste ouverte : le mail composé ne doit pas être perdu.
    expect(screen.getByLabelText("Message")).toBeInTheDocument();
  });

  it("panne Gmail : la modale reste ouverte, sans repli et sans journal invalidé", async () => {
    // Un 502 se RETENTE : renvoyer le CGP vers son client mail sur une
    // panne passagère lui ferait perdre l'envoi depuis sa propre boîte.
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    vi.spyOn(apiMails, "envoyerMail").mockRejectedValue(
      new ApiError(502, "envoi_echoue", "Gmail n'a pas accepté le message."),
    );

    const { client } = renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    const invalider = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    await screen.findByLabelText("Message");

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() =>
      /* DANS LA MODALE : un refus en toast passerait inaperçu, et « Envoyer »
         rendrait la main sans un mot sur une panne Gmail. */
      expect(screen.getByText("Gmail n'a pas accepté le message.")).toBeInTheDocument(),
    );
    expect(screen.getByLabelText("Message")).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /Ouvrir dans la messagerie/ }),
    ).not.toBeInTheDocument();
    expect(invalider).not.toHaveBeenCalled();
  });

  it("double-clic sur Envoyer : un seul mail part", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    let resoudre: ((mail: apiMails.MailEnvoye) => void) | undefined;
    const envoi = vi
      .spyOn(apiMails, "envoyerMail")
      .mockImplementation(() => new Promise((res) => { resoudre = res; }));
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    await screen.findByLabelText("Message");

    const bouton = screen.getByRole("button", { name: /^Envoyer$/ });
    fireEvent.click(bouton);
    await waitFor(() => expect(bouton).toBeDisabled());
    fireEvent.click(bouton);
    resoudre!(mailEnvoye);

    await waitFor(() => expect(envoi).toHaveBeenCalledTimes(1));
  });

  it("copie le mail dans le presse-papier", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    vi.spyOn(apiLienDepot, "genererLienDepot").mockResolvedValue(lienCree);

    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Copier/ }));

    await waitFor(() => expect(writeText).toHaveBeenCalled());
    expect(writeText.mock.calls[0][0]).toContain("Bonjour Luc,");
  });
});

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Martin", prenom: "Luc",
    date_naissance: null,
    telephone: "06 10 20 30 40", email: "l.martin@exemple.fr",
    origine: "cold_call", statut_lead: "rdv_pris", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: null, entreprise: null, linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

function prospect(surcharges: Partial<Prospect> = {}): Prospect {
  return {
    id: "p1", civilite: "M.", nom: "Martin", prenom: "Luc",
    telephone: "06 10 20 30 40", email: "l.martin@exemple.fr",
    conseiller_id: null, conseiller_nom: null,
    etape: "r1", date_prochain_rdv: "2026-08-18", heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1",
    statut_opportunite: "en_cours",
    date_relance: null,
    profil: { objectifs: [] },
    photo_url: null, rdv_manque: false, issue_perte: null, commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    ...surcharges,
  };
}

describe("intégration dans les modales de RDV", () => {
  it("PlanifierRDVModal propose le mail une fois la date saisie", () => {
    renderAvecQuery(
      <PlanifierRDVModal lead={lead()} onClose={() => {}} onConfirm={async () => {}} />,
    );
    const bouton = screen.getByRole("button", { name: /Préparer le mail/ });
    expect(bouton).toBeDisabled();
    poserUneDate();
    expect(bouton).not.toBeDisabled();
  });

  it("ReporterRdvModal propose le mail sur la nouvelle date", () => {
    renderAvecQuery(
      <ReporterRdvModal prospect={prospect()} onClose={() => {}} onConfirm={async () => {}} />,
    );
    const bouton = screen.getByRole("button", { name: /Préparer le mail/ });
    expect(bouton).toBeDisabled();
    poserUneDate();
    expect(bouton).not.toBeDisabled();
  });

  it("le bloc des modales porte l'identité de la personne pour le lien de dépôt", async () => {
    const lireEtat = vi
      .spyOn(apiLienDepot, "etatLienDepot")
      .mockResolvedValue(etatVivant());
    // Un RDV de R0 (étape à pièces) : la préparation va chercher le lien.
    renderAvecQuery(
      <ReporterRdvModal
        prospect={prospect({ id: "prospect-42", etape: "r0" })}
        onClose={() => {}}
        onConfirm={async () => {}}
      />,
    );
    poserUneDate();
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));

    await waitFor(() => expect(lireEtat).toHaveBeenCalledWith("prospect-42"));
  });
});

// Atteindre ses modèles depuis la modale.
describe("lien vers les réglages", () => {
  it("ouvre les modèles dans un nouvel onglet", async () => {
    // L'étape de `propsBase` réclame des pièces : préparer le mail va lire le
    // lien de dépôt. Ce test ne juge que le lien vers les Réglages, un lien
    // vivant suffit à laisser la préparation aboutir.
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    const lien = await screen.findByRole("link", { name: /Modifier mes modèles/ });
    // Les modèles vivent dans l'onglet Mails, rubrique Modèles de mails, que
    // le lien doit nommer : sans ?section=, la page s'ouvre sur Compte ; sans
    // ?rubrique=, le rail retombe sur sa première entrée (Boîte d'envoi Gmail).
    expect(lien).toHaveAttribute("href", "/reglages?section=mails&rubrique=modeles");
    // Nouvel onglet : la modale s'ouvre par-dessus l'avancée d'étape,
    // naviguer dans le même onglet perdrait la saisie en cours.
    expect(lien).toHaveAttribute("target", "_blank");
  });
});

/**
 * Invitation Google Agenda et Google Meet. Deux cases : l'invitation, et son Meet
 * qui ne sert qu'en visio. Rien n'est déduit du type de rendez-vous.
 *
 * Le piège que ces tests gardent : un conseiller dont la boîte a été
 * connectée avant l'ajout de l'agenda a un jeton sans autorisation d'agenda. Son
 * mail doit partir, et l'écran doit lui dire de reconnecter sa boîte.
 */
describe("invitation Google Agenda", () => {
  const propsAvecHeure = { ...propsBase, heureRdv: "14:30" };

  async function ouvrirAvecHeure() {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    renderAvecQuery(<PreparerMailRdv {...propsAvecHeure} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    return (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
  }

  it("les deux cases sont décochées à l'ouverture", async () => {
    await ouvrirAvecHeure();
    expect(screen.getByLabelText(/invitation Google Agenda/)).not.toBeChecked();
    expect(screen.getByLabelText(/lien Google Meet/)).not.toBeChecked();
  });

  it("sans heure de rendez-vous, l'invitation est impossible et le dit", async () => {
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    renderAvecQuery(<PreparerMailRdv {...propsBase} />);
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    await screen.findByLabelText("Message");

    expect(screen.getByLabelText(/invitation Google Agenda/)).toBeDisabled();
    expect(screen.getByText("Heure requise pour l'invitation.")).toBeInTheDocument();
  });

  it("le Meet ne se coche pas sans invitation", async () => {
    await ouvrirAvecHeure();
    expect(screen.getByLabelText(/lien Google Meet/)).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
    expect(screen.getByLabelText(/lien Google Meet/)).not.toBeDisabled();
  });

  it("choisir la visio pose l'ancre dans l'aperçu, le présentiel la retire", async () => {
    /* Le Meet est un choix de LIEU (présentiel ou visio, jamais les deux) : il se
       quitte en choisissant l'autre lieu, pas en décochant. Détail du lieu :
       preparer-mail-rdv-lieu.test.tsx. */
    const corps = await ouvrirAvecHeure();
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
    fireEvent.click(screen.getByLabelText(/lien Google Meet/));

    expect(corps.value).toContain("Lien de la visioconférence : {lien_visio}");
    // Avant la signature : le lien ne se lit pas sous les mentions légales.
    expect(corps.value.indexOf("{lien_visio}")).toBeLessThan(
      corps.value.indexOf("{signature}"),
    );

    fireEvent.click(screen.getByLabelText("Présentiel"));
    expect(corps.value).not.toContain("{lien_visio}");
  });

  it("décocher l'invitation décoche le Meet et retire l'ancre", async () => {
    const corps = await ouvrirAvecHeure();
    const avant = corps.value;
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
    fireEvent.click(screen.getByLabelText(/lien Google Meet/));
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));

    expect(screen.getByLabelText(/lien Google Meet/)).not.toBeChecked();
    expect(corps.value).toBe(avant);
  });

  it("envoie le créneau saisi, et rien sans case cochée", async () => {
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue(mailEnvoye);
    await ouvrirAvecHeure();

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));
    await waitFor(() => expect(envoi).toHaveBeenCalled());
    expect(envoi.mock.calls[0][1].agenda).toBeUndefined();
  });

  it("coché : envoie le créneau au serveur", async () => {
    const envoi = vi.spyOn(apiMails, "envoyerMail").mockResolvedValue({
      ...mailEnvoye,
      agenda: {
        invitation_creee: true,
        lien_visio: "https://meet.google.com/abc-defg-hij",
        motif: null,
      },
    });
    await ouvrirAvecHeure();
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
    fireEvent.click(screen.getByLabelText(/lien Google Meet/));

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() => expect(envoi).toHaveBeenCalled());
    expect(envoi.mock.calls[0][1].agenda).toEqual({
      date_rdv: "2026-08-20",
      heure_rdv: "14:30",
      // L'étape de la modale colore l'événement.
      etape: "r0",
      avec_visio: true,
    });
    // L'invitation ne s'annonce pas en toast : ce qui compte est qu'elle parte,
    // et c'est le corps de la requête qui le dit.
    await waitFor(() =>
      expect(screen.queryByLabelText("Message")).not.toBeInTheDocument(),
    );
  });

  it("jeton sans agenda : le mail part, la modale dit de reconnecter la boîte", async () => {
    /** LE PIÈGE PRINCIPAL. Google n'ajoute pas un scope rétroactivement :
     *  tous les conseillers connectés avant l'ajout de l'agenda ont un jeton qui envoie
     *  des mails et refuse l'agenda. Le mail ne doit JAMAIS être la
     *  victime, et l'action à faire ne doit pas s'effacer avec un toast. */
    vi.spyOn(apiMails, "envoyerMail").mockResolvedValue({
      ...mailEnvoye,
      agenda: { invitation_creee: false, lien_visio: null, motif: "scope_manquant" },
    });
    await ouvrirAvecHeure();
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
    fireEvent.click(screen.getByLabelText(/lien Google Meet/));

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    // Le mail est parti sans le dire (pas de toast), mais l'action qui reste à
    // faire, elle, s'affiche dans la modale.
    expect(
      await screen.findByText(/Invitation non créée : reconnectez Google/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ouvrir les Réglages/ })).toHaveAttribute(
      "href",
      // L'onglet ET la rubrique sont NOMMÉS : la boîte d'envoi vit dans l'onglet
      // Mails, rubrique Boîte d'envoi Gmail, et sans les deux la page retombe sur
      // la mauvaise carte.
      "/reglages?section=mails&rubrique=boite-gmail",
    );
    // Plus d'envoi proposé : le mail est déjà chez le client.
    expect(screen.queryByRole("button", { name: /^Envoyer$/ })).not.toBeInTheDocument();
    // « Fermer » du contenu, pas la croix de la fenêtre (dont le nom
    // accessible est « Fermer la fenêtre »).
    fireEvent.click(screen.getByRole("button", { name: /^Fermer$/ }));
    await waitFor(() =>
      expect(screen.queryByLabelText("Message")).not.toBeInTheDocument(),
    );
  });

  it("invitation créée sans Meet : la modale le dit aussi", async () => {
    vi.spyOn(apiMails, "envoyerMail").mockResolvedValue({
      ...mailEnvoye,
      agenda: {
        invitation_creee: true,
        lien_visio: null,
        motif: "visio_indisponible",
      },
    });
    await ouvrirAvecHeure();
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));
    fireEvent.click(screen.getByLabelText(/lien Google Meet/));

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    expect(
      await screen.findByText(/Invitation sans lien Meet/),
    ).toBeInTheDocument();
  });

  it("le journal est rafraîchi même quand l'invitation a échoué", async () => {
    // Le mail EST parti : sa ligne doit apparaître au journal, quoi qu'il soit
    // advenu de l'agenda.
    vi.spyOn(apiLienDepot, "etatLienDepot").mockResolvedValue(etatVivant());
    vi.spyOn(apiMails, "envoyerMail").mockResolvedValue({
      ...mailEnvoye,
      agenda: { invitation_creee: false, lien_visio: null, motif: "echec" },
    });
    const { client } = renderAvecQuery(<PreparerMailRdv {...propsAvecHeure} />);
    const invalider = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(screen.getByRole("button", { name: /Préparer le mail/ }));
    await screen.findByLabelText("Message");
    fireEvent.click(screen.getByLabelText(/invitation Google Agenda/));

    fireEvent.click(screen.getByRole("button", { name: /^Envoyer$/ }));

    await waitFor(() =>
      expect(
        invalider.mock.calls.map(([filtre]) =>
          JSON.stringify((filtre as { queryKey?: unknown })?.queryKey),
        ),
      ).toContain(JSON.stringify(["crm", "journal", "p1"])),
    );
  });
});
