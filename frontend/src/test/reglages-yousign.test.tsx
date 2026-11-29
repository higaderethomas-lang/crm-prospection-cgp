/**
 * Carte « Signature électronique » des Réglages : le compte Yousign du
 * cabinet. Montage direct
 * du composant, client API doublé sur `@/lib/api-yousign`.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { CarteCompteYousign } from "@/components/reglages/CarteCompteYousign";
import * as api from "@/lib/api-yousign";
import type { EtatCompteYousign } from "@/lib/api-yousign";
import { ApiError } from "@/lib/api-core";

const VIDE: EtatCompteYousign = {
  configure: false, modifiable: true, email_masque: null, espace: null,
  etat: null, message: null, dernier_controle_le: null,
  consentement_le: null, consentement_par: null, cabinet_nom: "Cabinet de développement",
};

const CONNECTE: EtatCompteYousign = {
  configure: true, modifiable: true, email_masque: "w***@cabinet.test",
  espace: { id: "ws_1", nom: "Siège" }, etat: "connecte", message: null,
  dernier_controle_le: "2026-09-25T10:00:00Z",
  consentement_le: "2026-09-25T10:00:00Z", consentement_par: "Wilfrid BOUVIER",
  cabinet_nom: "Cabinet de développement",
};

const CASE = "J'autorise CRM Prospection à utiliser ce compte Youtrust (Yousign) pour le cabinet";
const PHRASE_NON_TITULAIRE = "Modifiable par le titulaire seul.";

function renderCarte() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <CarteCompteYousign />
      </QueryClientProvider>,
    ),
  };
}

function remplir() {
  fireEvent.change(screen.getByLabelText("E-mail du compte Youtrust (Yousign)"), {
    target: { value: "w.bouvier@cabinet.test" },
  });
  fireEvent.change(screen.getByLabelText("Mot de passe du compte Youtrust (Yousign)"), {
    target: { value: "secret-yousign" },
  });
  fireEvent.click(screen.getByRole("checkbox", { name: CASE }));
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CarteCompteYousign", () => {
  it("non configuré, titulaire : formulaire, Connecter grisé tant que tout n'est pas rempli", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    const { container } = renderCarte();
    // Chargement : le squelette (qui a remplacé le rouet), avant que la promesse de lecture ne se résolve.
    expect(container.querySelector('[role="status"]')).toHaveTextContent("Chargement du compte…");

    expect(
      await screen.findByText("Aucun compte enregistré."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Mot de passe du compte Youtrust (Yousign)")).toHaveAttribute("type", "password");
    expect(screen.getByRole("button", { name: "Connecter" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Tester la connexion" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Supprimer" })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("E-mail du compte Youtrust (Yousign)"), {
      target: { value: "w.bouvier@cabinet.test" },
    });
    fireEvent.change(screen.getByLabelText("Mot de passe du compte Youtrust (Yousign)"), {
      target: { value: "secret-yousign" },
    });
    // E-mail et mot de passe remplis, case non cochée : toujours grisé.
    expect(screen.getByRole("button", { name: "Connecter" })).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox", { name: CASE }));
    expect(screen.getByRole("button", { name: "Connecter" })).toBeEnabled();
  });

  it("un e-mail sans forme d'adresse se dit sous le champ, Connecter reste grisé", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    renderCarte();
    await screen.findByText("Aucun compte enregistré.");
    remplir();
    const champ = screen.getByLabelText("E-mail du compte Youtrust (Yousign)");
    fireEvent.change(champ, { target: { value: "pasunemail" } });
    expect(screen.getByText(/Adresse e-mail invalide/)).toBeInTheDocument();
    expect(champ).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Connecter" })).toBeDisabled();

    fireEvent.change(champ, { target: { value: "w.bouvier@cabinet.test" } });
    expect(screen.queryByText(/Adresse e-mail invalide/)).toBeNull();
    expect(screen.getByRole("button", { name: "Connecter" })).toBeEnabled();
  });

  it("la marque nomme le cabinet visé", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue({
      ...VIDE, cabinet_nom: "Fabre Patrimoine",
    });
    renderCarte();
    expect(await screen.findByText("Tout le cabinet : Fabre Patrimoine")).toBeInTheDocument();
  });

  it("connecter : corps envoyé, puis état connecté, mot de passe jamais réaffiché", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    const enregistrer = vi.spyOn(api, "enregistrerCompteYousign").mockResolvedValue(CONNECTE);
    renderCarte();
    await screen.findByText("Aucun compte enregistré.");

    remplir();
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    await waitFor(() =>
      expect(enregistrer).toHaveBeenCalledWith({
        email: "w.bouvier@cabinet.test", mot_de_passe: "secret-yousign",
        workspace_id: null, consentement: true,
      }),
    );
    expect(await screen.findByText("Connecté")).toBeInTheDocument();
    expect(screen.getByText("w***@cabinet.test")).toBeInTheDocument();
    expect(screen.getByText("Siège")).toBeInTheDocument();
    expect(screen.getByText("Wilfrid BOUVIER, le 25/09/2026")).toBeInTheDocument();
    expect(screen.queryByLabelText("Mot de passe du compte Youtrust (Yousign)")).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue("secret-yousign")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain("secret-yousign");
  });

  it("connecter : le mot de passe quitte le cache de la mutation après succès", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    vi.spyOn(api, "enregistrerCompteYousign").mockResolvedValue(CONNECTE);
    const { client } = renderCarte();
    await screen.findByText("Aucun compte enregistré.");

    remplir();
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    expect(await screen.findByText("Connecté")).toBeInTheDocument();
    // `enregistrerM.reset()` (carte) détache l'observateur, et `gcTime: 0`
    // (hook) fait ramasser la mutation dès qu'elle n'est plus observée : le
    // mot de passe ne doit plus vivre nulle part dans le cache de requêtes.
    await waitFor(() => expect(client.getMutationCache().getAll()).toHaveLength(0));
  });

  it("refus de Yousign : le message du serveur s'affiche tel quel", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    vi.spyOn(api, "enregistrerCompteYousign").mockRejectedValue(
      new ApiError(
        422, "double_authentification",
        "La double authentification est active sur ce compte Youtrust (Yousign) : l'application ne peut pas s'y connecter seul. Désactivez-la dans les paramètres de sécurité de votre compte Youtrust, puis réessayez.",
      ),
    );
    renderCarte();
    await screen.findByText("Aucun compte enregistré.");

    remplir();
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    const message = await screen.findByText(/La double authentification est active/);
    expect(message).toHaveClass("text-destructive");
  });

  it("espace à choisir : la liste apparaît, le second envoi porte workspace_id", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    const enregistrer = vi.spyOn(api, "enregistrerCompteYousign")
      .mockRejectedValueOnce(
        new ApiError(
          409, "espace_a_choisir",
          "Le compte Youtrust (Yousign) contient plusieurs espaces de travail : choisissez celui où partiront les demandes de signature.",
          { espaces: [{ id: "ws_1", nom: "Siège" }, { id: "ws_2", nom: "Agence" }] } as never,
        ),
      )
      .mockResolvedValueOnce({ ...CONNECTE, espace: { id: "ws_2", nom: "Agence" } });
    renderCarte();
    await screen.findByText("Aucun compte enregistré.");

    remplir();
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    expect(await screen.findByText(/plusieurs espaces de travail/)).toBeInTheDocument();
    const choix = screen.getByRole("combobox", { name: "Espace de travail" });
    expect(screen.getByRole("button", { name: "Connecter" })).toBeDisabled();

    fireEvent.keyDown(choix, { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Agence" }));
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    await waitFor(() => expect(enregistrer).toHaveBeenCalledTimes(2));
    expect(enregistrer.mock.calls[1][0]).toEqual({
      email: "w.bouvier@cabinet.test", mot_de_passe: "secret-yousign",
      workspace_id: "ws_2", consentement: true,
    });
    expect(await screen.findByText("Agence")).toBeInTheDocument();
  });

  it("espace à choisir avec une liste vide : pas de Select, Connecter reste utilisable", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    vi.spyOn(api, "enregistrerCompteYousign").mockRejectedValue(
      new ApiError(
        409, "espace_a_choisir",
        "Le compte Youtrust (Yousign) contient plusieurs espaces de travail : choisissez celui où partiront les demandes de signature.",
        { espaces: [] } as never,
      ),
    );
    renderCarte();
    await screen.findByText("Aucun compte enregistré.");

    remplir();
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    expect(await screen.findByText(/plusieurs espaces de travail/)).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Espace de travail" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connecter" })).toBeEnabled();
  });

  it("espace inconnu (422 avec details.espaces) : la phrase du serveur, jamais [object Object]", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(VIDE);
    vi.spyOn(api, "enregistrerCompteYousign").mockRejectedValue(
      new ApiError(
        422, "espace_inconnu", "Cet espace de travail n'existe pas dans le compte Youtrust (Yousign).",
        { espaces: [{ id: "ws_1", nom: "Siège" }] } as never,
      ),
    );
    renderCarte();
    await screen.findByText("Aucun compte enregistré.");

    remplir();
    fireEvent.click(screen.getByRole("button", { name: "Connecter" }));

    expect(
      await screen.findByText("Cet espace de travail n'existe pas dans le compte Youtrust (Yousign)."),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("[object Object]");
    expect(screen.getByRole("combobox", { name: "Espace de travail" })).toBeInTheDocument();
  });

  it("non-titulaire, compte configuré : lecture seule, aucun formulaire ni geste", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue({ ...CONNECTE, modifiable: false });
    renderCarte();

    expect(await screen.findByText("Connecté")).toBeInTheDocument();
    expect(screen.getByText(PHRASE_NON_TITULAIRE)).toBeInTheDocument();
    expect(screen.queryByLabelText("E-mail du compte Youtrust (Yousign)")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tester la connexion" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Modifier" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Supprimer" })).not.toBeInTheDocument();
  });

  it("non-titulaire, aucun compte : la phrase, pas de formulaire", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue({ ...VIDE, modifiable: false });
    renderCarte();

    expect(
      await screen.findByText("Aucun compte enregistré."),
    ).toBeInTheDocument();
    expect(screen.getByText(PHRASE_NON_TITULAIRE)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connecter" })).not.toBeInTheDocument();
  });

  it("à reconnecter : badge et message stocké", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue({
      ...CONNECTE, etat: "a_reconnecter",
      message: "La notification de signature n'existe plus chez Youtrust (Yousign) : le titulaire doit réenregistrer les accès dans Réglages.",
    });
    renderCarte();

    expect(await screen.findByText("À reconnecter")).toBeInTheDocument();
    expect(
      screen.getByText(/La notification de signature n'existe plus chez Youtrust/),
    ).toHaveClass("text-destructive");
  });

  it("modifier rouvre le formulaire vide ; Annuler le referme", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(CONNECTE);
    renderCarte();

    fireEvent.click(await screen.findByRole("button", { name: "Modifier" }));
    expect(screen.getByLabelText("E-mail du compte Youtrust (Yousign)")).toHaveValue("");
    expect(screen.getByLabelText("Mot de passe du compte Youtrust (Yousign)")).toHaveValue("");
    expect(screen.getByRole("checkbox", { name: CASE })).not.toBeChecked();

    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByLabelText("E-mail du compte Youtrust (Yousign)")).not.toBeInTheDocument();
  });

  it("supprimer demande confirmation, puis appelle supprimerCompteYousign", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(CONNECTE);
    const supprimer = vi.spyOn(api, "supprimerCompteYousign").mockResolvedValue(undefined);
    renderCarte();

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    const dialogue = await screen.findByRole("alertdialog");
    expect(
      within(dialogue).getByText("Supprimer le compte Youtrust (Yousign) du cabinet ?"),
    ).toBeInTheDocument();
    expect(supprimer).not.toHaveBeenCalled();

    fireEvent.click(within(dialogue).getByRole("button", { name: "Supprimer" }));
    await waitFor(() => expect(supprimer).toHaveBeenCalledTimes(1));
  });

  it("tester : compte rendu si connecté ; refus du serveur affiché", async () => {
    vi.spyOn(api, "lireCompteYousign").mockResolvedValue(CONNECTE);
    const tester = vi.spyOn(api, "testerCompteYousign");
    tester.mockResolvedValueOnce(CONNECTE);
    const { unmount } = renderCarte();

    fireEvent.click(await screen.findByRole("button", { name: "Tester la connexion" }));
    expect(await screen.findByText("Connexion à Youtrust (Yousign) vérifiée.")).toBeInTheDocument();
    unmount();

    tester.mockRejectedValueOnce(
      new ApiError(503, "yousign_injoignable", "Youtrust (Yousign) ne répond pas. Réessayez dans quelques minutes."),
    );
    renderCarte();
    fireEvent.click(await screen.findByRole("button", { name: "Tester la connexion" }));
    expect(
      await screen.findByText("Youtrust (Yousign) ne répond pas. Réessayez dans quelques minutes."),
    ).toBeInTheDocument();
  });

  it("panne de lecture : message et Réessayer ; aucun cabinet : phrase du serveur sans Réessayer", async () => {
    const lire = vi.spyOn(api, "lireCompteYousign");
    lire.mockRejectedValueOnce(new Error("réseau"));
    const { unmount } = renderCarte();

    expect(
      await screen.findByText("L'état du compte Youtrust (Yousign) n'a pas pu être chargé."),
    ).toBeInTheDocument();
    lire.mockResolvedValueOnce(VIDE);
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    expect(
      await screen.findByText("Aucun compte enregistré."),
    ).toBeInTheDocument();
    unmount();

    lire.mockRejectedValueOnce(
      new ApiError(409, "aucun_cabinet", "Vous n'êtes rattaché à aucun cabinet : le compte Youtrust (Yousign) se règle par cabinet."),
    );
    renderCarte();
    expect(await screen.findByText(/rattaché à aucun cabinet/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Réessayer" })).not.toBeInTheDocument();
  });
});
