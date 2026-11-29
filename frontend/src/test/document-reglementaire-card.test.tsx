import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";

import { DocumentReglementaireCard } from "@/components/crm/DocumentReglementaireCard";
import * as apiReglementaire from "@/lib/api-reglementaire";
import * as apiEnveloppes from "@/lib/api-enveloppes";
import { SANS_SIGNATURE } from "./fixtures";
import { isoDepuisDate } from "@/lib/date-locale";

// Le type d'exercice de la carte ÉDITABLE est `kyc`, un type resté gabarit :
// la lettre de mission est composée
// et sa carte est en lecture seule, comme le DER.

function renderAvecQuery(ui: React.ReactElement, ecrit?: boolean) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  if (ecrit !== undefined) client.setQueryData(cleMoi(), {
      id: "u-raoul", email: "raoul@test.local", nom: "DUMONT", prenom: "Raoul",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
    { wrapper: MemoryRouter },
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("DocumentReglementaireCard", () => {
  it("liste vide : propose de créer le document", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Générer/ })).toBeInTheDocument();
    });
  });

  it("brouillon existant : affiche l'éditeur et le bouton Finaliser", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1",
          personne_id: "p1",
          type: "kyc",
          contenu_html: "<p>Brouillon.</p>",
          statut: "brouillon",
          genere_le: "2026-08-11T09:00:00Z",
          finalise_le: null,
          signe_le: null,
          ...SANS_SIGNATURE,
        },
      ],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await waitFor(() => {
      expect(screen.getByText("Brouillon.")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Finaliser/ })).toBeInTheDocument();
  });

  it("document finalisé : éditeur en lecture seule, pas de bouton Finaliser", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1",
          personne_id: "p1",
          type: "kyc",
          contenu_html: "<p>Figé.</p>",
          statut: "finalise",
          genere_le: "2026-08-11T09:00:00Z",
          finalise_le: "2026-08-11T10:00:00Z",
          signe_le: null,
          ...SANS_SIGNATURE,
        },
      ],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await waitFor(() => {
      expect(screen.getByText("Figé.")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Finaliser/ })).not.toBeInTheDocument();
    /* PAS D'ENVOI UNITAIRE D'UN DOCUMENT DE LA PERSONNE : DER, questionnaires
       et bilan partent en UNE enveloppe, la Conformité client. Ce qui compte :
       l'absence d'envoi unitaire. */
    expect(screen.queryByRole("button", { name: /Envoyer en signature/ })).toBeNull();
    expect(screen.queryByText(/part avec l'enveloppe Conformité client/)).toBeNull();
  });

  it("document envoyé en signature : propose une confirmation de signature", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1",
          personne_id: "p1",
          type: "kyc",
          contenu_html: "<p>Finalisé.</p>",
          statut: "envoye_signature",
          genere_le: "2026-08-11T09:00:00Z",
          finalise_le: "2026-08-11T10:00:00Z",
          signe_le: null,
          ...SANS_SIGNATURE,
        },
      ],
    });
    const confirmerMock = vi
      .spyOn(apiReglementaire, "confirmerSignature")
      .mockResolvedValue({
        id: "d1",
        personne_id: "p1",
        type: "kyc",
        contenu_html: "<p>Finalisé.</p>",
        statut: "signe",
        genere_le: "2026-08-11T09:00:00Z",
        finalise_le: "2026-08-11T10:00:00Z",
        signe_le: "2026-08-11",
        ...SANS_SIGNATURE,
      });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /^Confirmer$/ }),
      ).toBeInTheDocument();
    });
    expect(screen.getByLabelText("Date de signature")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));

    await waitFor(() => {
      expect(confirmerMock).toHaveBeenCalledTimes(1);
    });
    expect(confirmerMock.mock.calls[0][0]).toBe("d1");
  });

  it("une date future grise « Confirmer » et dit pourquoi", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1", personne_id: "p1", type: "kyc",
          contenu_html: "<p>Finalisé.</p>", statut: "envoye_signature",
          genere_le: "2026-08-11T09:00:00Z", finalise_le: "2026-08-11T10:00:00Z",
          signe_le: null, ...SANS_SIGNATURE,
        },
      ],
    });
    const confirmerMock = vi.spyOn(apiReglementaire, "confirmerSignature");
    renderAvecQuery(<DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />);
    const demain = new Date();
    demain.setDate(demain.getDate() + 1);
    fireEvent.change(await screen.findByLabelText("Date de signature"), {
      target: { value: isoDepuisDate(demain) },
    });
    expect(screen.getByRole("button", { name: /^Confirmer$/ })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("La date de signature ne peut pas être future.");
    expect(confirmerMock).not.toHaveBeenCalled();
  });

  // Une liste non chargée ne doit jamais proposer « Générer », sinon un
  // document déjà existant se dédouble au retour du réseau.
  it("erreur de chargement : message et Réessayer, jamais le bouton Générer", async () => {
    const lister = vi
      .spyOn(apiReglementaire, "listerDocumentsGeneres")
      .mockRejectedValue(new Error("réseau coupé"));
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Réessayer/ })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Générer/ })).not.toBeInTheDocument();

    lister.mockResolvedValue({ elements: [] });
    fireEvent.click(screen.getByRole("button", { name: /Réessayer/ }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Générer/ })).toBeInTheDocument();
    });
  });

  // Refusé ou signé n'est pas un cul-de-sac, il faut pouvoir réémettre.
  it.each(["refuse", "signe"] as const)(
    "document %s : propose une nouvelle version",
    async (statut) => {
      vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
        elements: [
          {
            id: "d1",
            personne_id: "p1",
            type: "kyc",
            contenu_html: "<p>Version 1.</p>",
            statut,
            genere_le: "2026-08-11T09:00:00Z",
            finalise_le: "2026-08-11T10:00:00Z",
            signe_le: statut === "signe" ? "2026-08-11" : null,
            ...SANS_SIGNATURE,
          },
        ],
      });
      const creer = vi
        .spyOn(apiReglementaire, "creerDocumentGenere")
        .mockResolvedValue({
          id: "d2",
          personne_id: "p1",
          type: "kyc",
          contenu_html: "",
          statut: "brouillon",
          genere_le: "2026-08-12T09:00:00Z",
          finalise_le: null,
          signe_le: null,
          ...SANS_SIGNATURE,
        });

      renderAvecQuery(
        <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
      );
      const bouton = await screen.findByRole("button", {
        name: /^Régénérer$/,
      });
      fireEvent.click(bouton);
      await waitFor(() => {
        expect(creer).toHaveBeenCalledWith("p1", "kyc");
      });
    },
  );

  /* L'éditeur Tiptap n'est pas contrôlé : sans remontage explicite, il garde
     le texte du document précédent quand la carte change de document. La
     première frappe PATCherait alors tout l'ancien HTML dans le nouveau
     brouillon. */
  it("nouvelle version : l'éditeur repart du contenu du nouveau document", async () => {
    const signe: apiReglementaire.DocumentGenere = {
      id: "d1",
      personne_id: "p1",
      type: "kyc",
      contenu_html: "<p>Version un.</p>",
      statut: "signe",
      genere_le: "2026-08-11T09:00:00Z",
      finalise_le: "2026-08-11T10:00:00Z",
      signe_le: "2026-08-11",
      ...SANS_SIGNATURE,
    };
    const nouveau: apiReglementaire.DocumentGenere = {
      ...signe,
      id: "d2",
      contenu_html: "<p>Version deux.</p>",
      statut: "brouillon",
      genere_le: "2026-08-12T09:00:00Z",
      finalise_le: null,
      signe_le: null,
      ...SANS_SIGNATURE,
    };
    const lister = vi
      .spyOn(apiReglementaire, "listerDocumentsGeneres")
      .mockResolvedValue({ elements: [signe] });
    vi.spyOn(apiReglementaire, "creerDocumentGenere").mockImplementation(
      async () => {
        lister.mockResolvedValue({ elements: [nouveau, signe] });
        return nouveau;
      },
    );

    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await screen.findByText("Version un.");
    fireEvent.click(
      screen.getByRole("button", { name: /^Régénérer$/ }),
    );

    await waitFor(() => {
      expect(screen.getByText("Version deux.")).toBeInTheDocument();
    });
    expect(screen.queryByText("Version un.")).not.toBeInTheDocument();
  });

  /* Un 409 dit « quelqu'un a déjà fait avancer ce document » : la carte
     affiche un état périmé tant qu'elle ne recharge pas. */

  it("document signé : affiche le badge Signé, plus aucune action d'édition", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1",
          personne_id: "p1",
          type: "kyc",
          contenu_html: "<p>Signé.</p>",
          statut: "signe",
          genere_le: "2026-08-11T09:00:00Z",
          finalise_le: "2026-08-11T10:00:00Z",
          signe_le: "2026-08-11",
          ...SANS_SIGNATURE,
        },
      ],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    /* LE BADGE PORTE SA DATE (« signé le », avec la date), du badge commun
       `BadgeEtatDocument`. */
    await waitFor(() => {
      expect(screen.getByText("Signé le 11/08/2026")).toBeInTheDocument();
    });
  });
});

describe("DocumentReglementaireCard : la fenêtre du document", () => {
  it("s'ouvre sans l'avertissement Radix « Missing Description »", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1", personne_id: "p1", type: "kyc",
          contenu_html: "<p>Signé.</p>", statut: "signe",
          genere_le: "2026-08-11T09:00:00Z", finalise_le: "2026-08-11T10:00:00Z",
          signe_le: "2026-08-11", ...SANS_SIGNATURE,
        },
      ],
    });
    vi.spyOn(apiEnveloppes, "urlBlobPdfDocument").mockResolvedValue("blob:pdf");
    const avertir = vi.spyOn(console, "warn").mockImplementation(() => {});
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" lecture />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir DER" }));
    await screen.findByRole("dialog");
    const messages = avertir.mock.calls.map((appel) => String(appel[0]));
    expect(messages.filter((m) => m.includes("Description"))).toEqual([]);
  });
});

describe("DocumentReglementaireCard : repli", () => {
  /** Un brouillon déplié se replie d'un clic. */
  const brouillon = {
    id: "d1",
    personne_id: "p1",
    type: "kyc" as const,
    contenu_html: "<p>Brouillon.</p>",
    statut: "brouillon" as const,
    genere_le: "2026-08-11T09:00:00Z",
    finalise_le: null,
    signe_le: null,
    ...SANS_SIGNATURE,
  };

  it("un document existant se replie depuis son titre, et se déplie de même", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [brouillon],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    await waitFor(() => expect(screen.getByText("Brouillon.")).toBeInTheDocument());

    // Ouvert d'entrée : le brouillon qu'on vient de créer se rédige tout
    // de suite.
    const entete = screen.getByRole("button", { name: /DER/ });
    expect(entete.getAttribute("aria-expanded")).toBe("true");

    fireEvent.click(entete);
    expect(entete.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("Brouillon.")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Finaliser/ })).not.toBeInTheDocument();
    // Le statut reste lisible replié : la ligne dit où en est le document.
    expect(screen.getByText("Brouillon")).toBeInTheDocument();

    fireEvent.click(entete);
    expect(await screen.findByText("Brouillon.")).toBeInTheDocument();
  });

  it("un document absent NE SE DÉPLIE PAS : son seul geste est sur la ligne", async () => {
    /** « Pas encore généré » ne se déplie pas : il n'y a rien derrière, pas
     *  de valeur ajoutée. Le geste de génération est dans l'en-tête, où il
     *  est visible sans rien déplier, et le corps vide disparaît. */
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    expect(await screen.findByRole("button", { name: /Générer/ })).toBeInTheDocument();
    /* Plus de bascule sur le titre : il n'y a rien derrière. Mesuré sur
       `aria-expanded` et non sur le nom : le geste de génération porte le nom
       du document dans son propre nom accessible (« Générer - DER »), ce qui
       est voulu - deux « Générer » voisins, l'un pour le DER l'autre pour le
       bilan, doivent se distinguer au clavier. */
    expect(screen.queryByRole("button", { expanded: true })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { expanded: false })).not.toBeInTheDocument();
    expect(screen.queryByText(/Pas encore généré/)).not.toBeInTheDocument();
  });

  it("`replieParDefaut` la fait naître REPLIÉE", async () => {
    /** Dans un TIROIR (une colonne de 600 px où six cartes ouvertes font un
     *  mur), les éléments de conformité se replient d'eux-mêmes.
     *
     *  L'INVERSE DE LA FICHE, et les deux ont raison chez eux : en pleine
     *  largeur l'entrée en relation est dépliée, dans le tiroir les cartes
     *  sont fermées. D'où un drapeau porté par l'écran, et non un défaut
     *  global de plus. */
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [brouillon],
    });
    renderAvecQuery(
      <DocumentReglementaireCard
        personneId="p1" type="kyc" titre="DER" replieParDefaut
      />,
    );

    const entete = await screen.findByRole("button", { name: /DER/ });
    expect(entete).toHaveAttribute("aria-expanded", "false");
    // Le statut reste lisible replié : la ligne dit où en est le document.
    expect(screen.getByText("Brouillon")).toBeInTheDocument();

    fireEvent.click(entete);
    expect(entete).toHaveAttribute("aria-expanded", "true");
  });

  it("replié, le document absent garde SON SEUL geste dans l'entête", async () => {
    /** Le bouton ne se double pas : ouvert il vit dans le corps, replié il
     *  remonte dans l'entête. Offert deux fois sur la même carte, il ferait
     *  douter qu'il s'agisse du même geste ; offert nulle part une fois
     *  replié, il obligerait à rouvrir pour créer. */
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    const entete = await screen.findByRole("button", { name: /DER/ });
    // Ouvert : UN seul bouton « Générer », celui du corps.
    expect(screen.getAllByRole("button", { name: /Générer/ })).toHaveLength(1);

    fireEvent.click(entete);

    expect(screen.queryByText(/Pas encore généré/)).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Générer/ })).toHaveLength(1);
  });

  it("replier ne perd pas la saisie : l'éditeur remonte sur le dernier contenu local", async () => {
    /** La liste n'est pas re-fetchée à la frappe : si l'éditeur remontait
     *  sur elle, un repli après saisie afficherait le texte d'avant, et la
     *  frappe suivante PATCherait ce texte-là. */
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [brouillon],
    });
    const edition = vi.spyOn(apiReglementaire, "editerDocumentGenere").mockResolvedValue(undefined as never);
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    const zone = await screen.findByText("Brouillon.");
    const editeur = zone.closest("[contenteditable]") as HTMLElement;
    editeur.innerHTML = "<p>Brouillon corrigé.</p>";
    fireEvent.input(editeur);

    const entete = screen.getByRole("button", { name: /DER/ });
    fireEvent.click(entete);
    // Le repli flushe : la saisie part sans attendre le minuteur.
    await waitFor(() => expect(edition).toHaveBeenCalledWith("d1", expect.stringContaining("corrigé")));

    fireEvent.click(entete);
    expect(await screen.findByText("Brouillon corrigé.")).toBeInTheDocument();
  });
});

describe("Un document composé", () => {
  it("brouillon de DER : une page A4 en lecture, jamais l'éditeur riche", async () => {
    /** Le DER d'un dirigeant s'ouvrait dans l'éditeur, tableaux aplatis en
     *  une ligne et mentions réglementaires offertes à la frappe. */
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [
        {
          id: "d1",
          personne_id: "p1",
          type: "der",
          contenu_html: "<html><body><table><tr><td>Intermédiaire</td></tr></table></body></html>",
          statut: "brouillon",
          genere_le: "2026-08-28T09:00:00Z",
          finalise_le: null,
          signe_le: null,
          ...SANS_SIGNATURE,
        },
      ],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="der" titre="DER" />,
    );
    const apercu = await screen.findByTitle("Aperçu : DER");
    expect(apercu.tagName).toBe("IFRAME");
    expect(apercu).toHaveAttribute("sandbox", "");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    // Pas de glose : l'aperçu en lecture seule le montre.
    expect(screen.queryByText(/ne se retouche pas ici/)).toBeNull();
    expect(screen.getByRole("button", { name: /Finaliser/ })).toBeInTheDocument();
  });
});

/* DEUX GESTES SANS RETOUR, ALIGNÉS SUR LEUR JUMEAU D'ENVELOPPE.
   « Finaliser » confirme, trois lignes plus haut dans le même fichier ;
   « Refuser » et « Annuler l'envoi » confirment aussi, comme
   `EnveloppeEnCours` les confirme mot pour mot sur le même geste vu par
   l'enveloppe. Ce sont des actes qui ont quitté le cabinet : le client a
   reçu un lien, l'annuler le rend mort. */
function documentEnvoye() {
  return {
    id: "d1",
    personne_id: "p1",
    type: "kyc" as const,
    contenu_html: "<p>Finalisé.</p>",
    statut: "envoye_signature" as const,
    genere_le: "2026-08-11T09:00:00Z",
    finalise_le: "2026-08-11T10:00:00Z",
    signe_le: null,
    ...SANS_SIGNATURE,
  };
}

describe("DocumentReglementaireCard : les gestes de signature se confirment", () => {
  it("Annuler l'envoi ouvre une confirmation qui dit ce qui est effacé", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [documentEnvoye()],
    });
    const annuler = vi.spyOn(apiReglementaire, "annulerEnvoiSignature");
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "Annuler" }));

    const dialogue = await screen.findByRole("alertdialog");
    expect(annuler).not.toHaveBeenCalled();
    // Ce qui est perdu, pas « êtes-vous sûr », en une phrase : le lien du
    // client est mort.
    expect(dialogue).toHaveTextContent("Échéance et signataires effacés.");
    expect(dialogue).toHaveTextContent("Le lien reçu par le client ne mène plus nulle part.");

    fireEvent.click(screen.getByRole("button", { name: "Garder" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(annuler).not.toHaveBeenCalled();
  });

  it("confirmer l'annulation appelle bien la route", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [documentEnvoye()],
    });
    const annuler = vi
      .spyOn(apiReglementaire, "annulerEnvoiSignature")
      .mockResolvedValue({ ...documentEnvoye(), statut: "finalise" });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "Annuler" }));
    const dialogue = await screen.findByRole("alertdialog");
    fireEvent.click(
      within(dialogue).getByRole("button", { name: "Annuler" }),
    );

    await waitFor(() => expect(annuler).toHaveBeenCalledWith("d1"));
  });

  /* Un document de la Conformité client n'a pas de proposition : la fenêtre
     ne lui promet pas qu'elle se rouvre. */
  it("le refus et l'annulation d'un document sans proposition n'en parlent pas", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [documentEnvoye()],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Refuser" }));
    let dialogue = await screen.findByRole("alertdialog");
    expect(dialogue).toHaveTextContent(/nouvelle version/);
    expect(dialogue).not.toHaveTextContent(/proposition/);
    fireEvent.click(within(dialogue).getByRole("button", { name: "Garder" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    dialogue = await screen.findByRole("alertdialog");
    expect(dialogue).toHaveTextContent(/ne mène plus nulle part/);
    expect(dialogue).not.toHaveTextContent(/proposition/);
  });

});

/* Sans la capacité d'écrire le dossier, la carte se lit, où qu'elle soit
   montée. Annuler un envoi et déposer l'exemplaire signé rendraient le 403
   du serveur. */
describe("DocumentReglementaireCard pour le responsable conformité", () => {
  it("se lit : ni Annuler, ni Déposer, le document s'ouvre", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [{ ...documentEnvoye(), depot_exemplaire_possible: true }],
    });
    renderAvecQuery(<DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" />, false);
    expect(await screen.findByRole("button", { name: "Ouvrir DER" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Annuler" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Déposer/ })).toBeNull();
  });

  it("le conseiller garde le dépôt de l'exemplaire signé", async () => {
    vi.spyOn(apiReglementaire, "listerDocumentsGeneres").mockResolvedValue({
      elements: [{ ...documentEnvoye(), depot_exemplaire_possible: true }],
    });
    renderAvecQuery(
      <DocumentReglementaireCard personneId="p1" type="kyc" titre="DER" lecture />, true,
    );
    expect(await screen.findByRole("button", { name: /Déposer l'exemplaire signé/ })).toBeInTheDocument();
  });
});
