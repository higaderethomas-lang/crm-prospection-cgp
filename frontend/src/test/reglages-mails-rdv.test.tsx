/**
 * Réglages des mails de rendez-vous : la signature libre
 * du CGP et ses modèles de mails, édition, enregistrement, réinitialisation.
 *
 * Depuis le rail secondaire de Réglages,
 * `CartesMailsRdv` rend UNE SEULE carte à la fois selon sa prop `rubrique` :
 * chaque test choisit celle qu'il exerce.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { CartesMailsRdv } from "@/components/reglages/CartesMailsRdv";
import * as api from "@/lib/api-reglages";
import { ApiError } from "@/lib/api";

function reglages(surcharges: Partial<api.ReglagesMailsRdv> = {}): api.ReglagesMailsRdv {
  return {
    signature: {
      texte: "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier",
      personnalisee: false,
      html: "Wilfrid BOUVIER<br>Gérant privé - Cabinet Garnier",
      structuree: null,
      mentions_cabinet: "",
    },
    variables: [
      { cle: "{bonjour_prenom}", description: "« Bonjour Prénom, »." },
      { cle: "{date}", description: "La date du rendez-vous." },
    ],
    modeles: [
      {
        cle: "r0", libelle: "Confirmation du R0 (bilan patrimonial)",
        objet: "Bilan patrimonial", corps: "{bonjour_prenom}\n\nÉchange du {date}.",
        personnalise: false, maj_le: null,
      },
      {
        cle: "rappel_veille", libelle: "Rappel de la veille (toutes étapes)",
        objet: "Rappel de notre rendez-vous", corps: "{bonjour_prenom}\n\nDemain.",
        personnalise: true, maj_le: "2026-08-17T09:00:00Z",
      },
    ],
    ...surcharges,
  };
}

function renderCartes(rubrique: "signature" | "modeles") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CartesMailsRdv rubrique={rubrique} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("CartesMailsRdv", () => {
  it("affiche la signature effective et la marque « par défaut »", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes("signature");
    const champ = (await screen.findByLabelText("Signature simple (texte)")) as HTMLTextAreaElement;
    expect(champ.value).toBe("Wilfrid BOUVIER\nGérant privé - Cabinet Garnier");
    expect(screen.getAllByText("Par défaut").length).toBeGreaterThan(0);
  });

  it("enregistre une signature libre et affiche l'état rendu par le serveur", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const poser = vi.spyOn(api, "poserSignatureMail").mockResolvedValue({
      texte: "Wilfrid\nAssocié fondateur", personnalisee: true,
      html: "Wilfrid<br>Associé fondateur", structuree: null,
      mentions_cabinet: "",
    });
    renderCartes("signature");
    fireEvent.change(await screen.findByLabelText("Signature simple (texte)"), {
      target: { value: "Wilfrid\nAssocié fondateur" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: /Enregistrer/ })[0]);
    await waitFor(() =>
      expect(poser).toHaveBeenCalledWith("Wilfrid\nAssocié fondateur"),
    );
    // Seule la carte Signature est montée (rubrique="signature") : sa
    // propre marque passe à « Personnalisé ».
    await waitFor(() => expect(screen.getAllByText("Personnalisé")).toHaveLength(1));
  });

  it("réinitialise la signature et retrouve celle du cabinet", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({
        signature: {
          texte: "Wilfrid\nAssocié", personnalisee: true,
          html: "Wilfrid<br>Associé", structuree: null,
          mentions_cabinet: "",
        },
      }),
    );
    const reinit = vi.spyOn(api, "reinitialiserSignatureMail").mockResolvedValue({
      texte: "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier", personnalisee: false,
      html: "Wilfrid BOUVIER<br>Gérant privé - Cabinet Garnier", structuree: null,
      mentions_cabinet: "",
    });
    renderCartes("signature");
    fireEvent.click(
      (await screen.findAllByRole("button", { name: /Réinitialiser/ }))[0],
    );
    // Le clic ouvre la confirmation, rien n'est encore effacé.
    const dialogue = await screen.findByRole("alertdialog");
    expect(within(dialogue).getByText(/Réinitialiser votre signature/)).toBeInTheDocument();
    expect(reinit).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Réinitialiser" }));
    await waitFor(() => expect(reinit).toHaveBeenCalled());
    const champ = (await screen.findByLabelText("Signature simple (texte)")) as HTMLTextAreaElement;
    await waitFor(() =>
      expect(champ.value).toBe("Wilfrid BOUVIER\nGérant privé - Cabinet Garnier"),
    );
  });

  /* LES VARIABLES ONT QUITTÉ L'EN-TÊTE DE CARTE : elles
     étaient quatre définitions grises lues à chaque visite des Réglages et
     utiles seulement pendant qu'on écrit un message. Elles sont dans le
     modèle ouvert, en pastilles : le nom se lit, le sens est à l'infobulle
     et au nom accessible, et le clic insère. */
  it("le modèle ouvert porte ses variables, leur sens avec elles", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes("modeles");
    // Carte fermée : aucune variable à l'écran.
    await screen.findByText("Confirmation du R0 (bilan patrimonial)");
    expect(screen.queryByText("{bonjour_prenom}")).toBeNull();

    fireEvent.click(
      await screen.findByRole("button", {
        name: /Confirmation du R0 \(bilan patrimonial\)/,
      }),
    );
    /* Régression : le sens de la variable n'était que dans le `title`, que
       les lecteurs d'écran n'annoncent pas de façon fiable.

       Le nom accessible porte la description ET commence par le libellé
       visible (WCAG 2.5.3) : la commande vocale trouve encore la pastille
       par son nom affiché. */
    const pastille = await screen.findByRole("button", {
      name: "{bonjour_prenom} : « Bonjour Prénom, ».",
    });
    expect(pastille).toHaveAttribute("title", "« Bonjour Prénom, ».");
    expect(pastille.textContent).toBe("{bonjour_prenom}");
  });

  it("cliquer une variable l'insère dans le message, au curseur", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes("modeles");
    fireEvent.click(
      await screen.findByRole("button", {
        name: /Confirmation du R0 \(bilan patrimonial\)/,
      }),
    );
    const message = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    message.setSelectionRange(0, 0);
    // Le nom accessible porte la description : la pastille
    // se prend par son début, qui est le libellé visible.
    fireEvent.click(screen.getByRole("button", { name: /^\{date\}/ }));
    await waitFor(() =>
      expect(message.value).toBe("{date}{bonjour_prenom}\n\nÉchange du {date}."),
    );
  });

  it("marque chaque modèle personnalisé ou par défaut", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes("modeles");
    expect(
      await screen.findByText("Confirmation du R0 (bilan patrimonial)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Rappel de la veille (toutes étapes)")).toBeInTheDocument();
    // Seule la carte Modèles est montée (rubrique="modeles") : le R0 est par
    // défaut, le rappel de veille est personnalisé (fixture).
    expect(screen.getAllByText("Par défaut")).toHaveLength(1);
    expect(screen.getAllByText("Personnalisé")).toHaveLength(1);
  });

  it("enregistre un modèle modifié", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const poser = vi.spyOn(api, "poserModeleMail").mockResolvedValue({
      cle: "r0", libelle: "Confirmation du R0 (bilan patrimonial)",
      objet: "Notre premier échange", corps: "{bonjour_prenom}\n\nÉchange du {date}.",
      personnalise: true, maj_le: "2026-08-17T10:00:00Z",
    });
    renderCartes("modeles");
    fireEvent.click(
      await screen.findByRole("button", {
        name: /Confirmation du R0 \(bilan patrimonial\)/,
      }),
    );
    fireEvent.change(await screen.findByLabelText("Objet"), {
      target: { value: "Notre premier échange" },
    });
    // Seule la carte Modèles est montée : son bouton « Enregistrer » est le
    // seul de l'écran.
    fireEvent.click(screen.getAllByRole("button", { name: /^Enregistrer$/ })[0]);
    await waitFor(() =>
      expect(poser).toHaveBeenCalledWith({
        cle: "r0",
        objet: "Notre premier échange",
        corps: "{bonjour_prenom}\n\nÉchange du {date}.",
      }),
    );
  });

  it("une variable inconnue affiche le message du serveur, rien n'est perdu", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    vi.spyOn(api, "poserModeleMail").mockRejectedValue(
      new ApiError(
        422,
        "variable_inconnue",
        "Ce texte contient des variables que l'application ne sait pas remplacer : {dat}.",
      ),
    );
    renderCartes("modeles");
    fireEvent.click(
      await screen.findByRole("button", {
        name: /Confirmation du R0 \(bilan patrimonial\)/,
      }),
    );
    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(corps, { target: { value: "Le {dat} du RDV" } });
    fireEvent.click(screen.getAllByRole("button", { name: /^Enregistrer$/ })[0]);
    expect(await screen.findByText(/\{dat\}/)).toBeInTheDocument();
    // Le texte fautif reste dans le champ : le CGP le corrige, il ne le
    // retape pas.
    expect(corps.value).toBe("Le {dat} du RDV");
  });

  it("réinitialise un modèle et retrouve le texte du cabinet", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const reinit = vi.spyOn(api, "reinitialiserModeleMail").mockResolvedValue({
      cle: "rappel_veille", libelle: "Rappel de la veille (toutes étapes)",
      objet: "Rappel de notre rendez-vous", corps: "{bonjour_prenom}\n\nDemain, le {date}.",
      personnalise: false, maj_le: null,
    });
    renderCartes("modeles");
    fireEvent.click(
      await screen.findByRole("button", { name: /Rappel de la veille/ }),
    );
    const boutons = await screen.findAllByRole("button", { name: /Réinitialiser/ });
    // Seule la carte Modèles est montée : son bouton « Réinitialiser » est
    // le seul de l'écran.
    fireEvent.click(boutons[0]);
    const dialogue = await screen.findByRole("alertdialog");
    expect(
      within(dialogue).getByText(/Réinitialiser le modèle « Rappel de la veille/),
    ).toBeInTheDocument();
    expect(reinit).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Réinitialiser" }));
    await waitFor(() => expect(reinit).toHaveBeenCalledWith("rappel_veille"));
    const corps = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    await waitFor(() =>
      expect(corps.value).toBe("{bonjour_prenom}\n\nDemain, le {date}."),
    );
  });

  it("un refus du serveur se dit sous les intitulés de l'écran", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    vi.spyOn(api, "poserModeleMail").mockRejectedValue(
      new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
        objet: "String should have at most 200 characters",
        corps: "String should have at most 5000 characters",
      }),
    );
    renderCartes("modeles");
    fireEvent.click(await screen.findByRole("button", { name: /Confirmation du R0/ }));
    fireEvent.change(await screen.findByLabelText("Objet"), { target: { value: "Rendez-vous" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    const refus = await screen.findByText(/doit faire au plus/);
    expect(refus.textContent).toMatch(/^Objet doit faire au plus 200 caract.* · Message doit faire/);
    expect(refus.textContent).not.toMatch(/\bobjet\b|\bcorps\b/);
  });

  // Un objet vide ou de trois espaces
  // laissait Enregistrer actif, et le refus du serveur disait « au moins 1
  // caractère » d'un objet qui en avait trois.
  it("un objet vide ou en espaces se dit sous le champ, rien ne part", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const poser = vi.spyOn(api, "poserModeleMail");
    renderCartes("modeles");
    fireEvent.click(await screen.findByRole("button", { name: /Confirmation du R0/ }));
    const champ = await screen.findByLabelText("Objet");
    fireEvent.change(champ, { target: { value: "   " } });
    expect(screen.getByText("Objet obligatoire.")).toBeInTheDocument();
    expect(champ).toHaveAttribute("aria-invalid", "true");
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toBeDisabled();
    fireEvent.click(enregistrer);
    expect(poser).not.toHaveBeenCalled();
  });

  it("une panne de chargement ne se lit pas comme « aucun modèle »", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockRejectedValue(new Error("panne"));
    // rubrique="signature" : l'absence du champ Signature ci-dessous a un
    // sens (le garde de chargement bloque AVANT le choix de la rubrique,
    // donc l'assertion vaudrait pareil avec "modeles", mais ce champ précis
    // n'a de rapport qu'avec la rubrique signature).
    renderCartes("signature");
    expect(await screen.findByText(/n'ont pas pu être chargés/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Signature simple (texte)")).not.toBeInTheDocument();
  });
});
