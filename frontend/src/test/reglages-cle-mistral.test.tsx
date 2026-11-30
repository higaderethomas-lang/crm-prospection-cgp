/**
 * Carte « Clé API Mistral » des Réglages (administrateur ou titulaire d'un
 * cabinet, une clé pour toute l'installation). Montage direct du composant,
 * client API doublé sur `@/lib/api-reglages` : aucun appel réel.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { CarteCleMistral } from "@/components/reglages/CarteCleMistral";
import * as api from "@/lib/api-reglages";
import { ApiError } from "@/lib/api";

function renderCarte() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CarteCleMistral />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CarteCleMistral", () => {
  it("état aucune : message, préalable, pas de Tester/Supprimer", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "aucune", suffixe: null, pose_le: null, erreur_le: null,
    });
    renderCarte();

    expect(await screen.findByText(/Aucune clé enregistrée : l'analyse des rendez-vous/)).toBeInTheDocument();
    expect(screen.getByText(/Prérequis : compte payant, DPA signé, Zero Data Retention\./)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tester" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Supprimer" })).not.toBeInTheDocument();
  });

  it("état active : champs séparés, pas de champ « par », boutons présents", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    renderCarte();

    expect(await screen.findByText("Active")).toBeInTheDocument();
    expect(screen.getByText("Statut")).toBeInTheDocument();
    expect(screen.getByText("Clé")).toBeInTheDocument();
    expect(screen.getByText("Enregistrée le")).toBeInTheDocument();
    expect(screen.getByText("••••••••wxyz")).toBeInTheDocument();
    expect(screen.getByText("25/09/2026")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\bpar\b/i);
    expect(screen.getByRole("button", { name: "Tester" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Supprimer" })).toBeInTheDocument();
    expect(screen.getByLabelText("Remplacer la clé")).toBeInTheDocument();
  });

  it("panne de chargement : message et bouton Réessayer relance la lecture", async () => {
    const lire = vi.spyOn(api, "lireCleMistral");
    lire.mockRejectedValueOnce(new Error("réseau"));
    renderCarte();

    expect(
      await screen.findByText("L'état de la clé n'a pas pu être chargé."),
    ).toBeInTheDocument();

    lire.mockResolvedValueOnce({
      etat: "aucune", suffixe: null, pose_le: null, erreur_le: null,
    });
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));

    expect(await screen.findByText(/Aucune clé enregistrée/)).toBeInTheDocument();
    expect(lire).toHaveBeenCalledTimes(2);
  });

  it("œil : révèle puis masque la clé ; échec de révélation affiché", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    const reveler = vi.spyOn(api, "revelerCleMistral").mockResolvedValue({
      cle_api: "abcd1234wxyz",
    });
    const { unmount } = renderCarte();
    await screen.findByText("••••••••wxyz");

    fireEvent.click(screen.getByRole("button", { name: "Afficher la clé" }));
    expect(await screen.findByText("abcd1234wxyz")).toBeInTheDocument();
    expect(reveler).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Masquer la clé" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Masquer la clé" }));
    expect(await screen.findByText("••••••••wxyz")).toBeInTheDocument();
    expect(screen.queryByText("abcd1234wxyz")).not.toBeInTheDocument();
    unmount();

    reveler.mockRejectedValueOnce(new Error("boom"));
    renderCarte();
    await screen.findByText("••••••••wxyz");
    fireEvent.click(screen.getByRole("button", { name: "Afficher la clé" }));
    expect(
      await screen.findByText("La clé n'a pas pu être affichée."),
    ).toBeInTheDocument();
  });

  it("œil : deux clics pendant la révélation ne font qu'un appel", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    let rendre: (v: { cle_api: string }) => void = () => {};
    const reveler = vi.spyOn(api, "revelerCleMistral").mockImplementation(
      () => new Promise((r) => { rendre = r; }),
    );
    renderCarte();
    await screen.findByText("••••••••wxyz");

    const oeil = screen.getByRole("button", { name: "Afficher la clé" });
    fireEvent.click(oeil);
    fireEvent.click(oeil);
    expect(reveler).toHaveBeenCalledTimes(1);
    expect(oeil).toBeDisabled();

    rendre({ cle_api: "abcd1234wxyz" });
    expect(await screen.findByText("abcd1234wxyz")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Masquer la clé" })).toBeEnabled();
  });

  it("œil : la valeur révélée disparaît après un remplacement de clé", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    vi.spyOn(api, "revelerCleMistral").mockResolvedValue({ cle_api: "abcd1234wxyz" });
    vi.spyOn(api, "poserCleMistral").mockResolvedValue({
      etat: "active", suffixe: "5678", pose_le: "2026-09-25T12:00:00Z", erreur_le: null,
    });
    renderCarte();
    await screen.findByText("••••••••wxyz");
    fireEvent.click(screen.getByRole("button", { name: "Afficher la clé" }));
    expect(await screen.findByText("abcd1234wxyz")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Remplacer la clé"), {
      target: { value: "cle-neuve-5678" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await vi.waitFor(() =>
      expect(screen.getByRole("button", { name: "Afficher la clé" })).toBeInTheDocument(),
    );
    expect(screen.queryByText("abcd1234wxyz")).not.toBeInTheDocument();
  });

  it("œil : la valeur révélée disparaît après suppression de la clé", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    vi.spyOn(api, "revelerCleMistral").mockResolvedValue({ cle_api: "abcd1234wxyz" });
    vi.spyOn(api, "supprimerCleMistral").mockResolvedValue(undefined);
    renderCarte();
    await screen.findByText("••••••••wxyz");
    fireEvent.click(screen.getByRole("button", { name: "Afficher la clé" }));
    expect(await screen.findByText("abcd1234wxyz")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Supprimer" }),
    );

    await vi.waitFor(() =>
      expect(screen.getByRole("button", { name: "Afficher la clé" })).toBeInTheDocument(),
    );
    expect(screen.queryByText("abcd1234wxyz")).not.toBeInTheDocument();
  });

  it("état erreur : message text-destructive daté « refusée par Mistral », boutons présents", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "erreur", suffixe: "wxyz", pose_le: "2026-09-20T08:00:00Z",
      erreur_le: "2026-09-24T09:00:00Z",
    });
    renderCarte();

    const message = await screen.findByText(/refusée par Mistral le 24\/09\/2026/);
    expect(message).toHaveClass("text-destructive");
    expect(screen.getByRole("button", { name: "Tester" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Supprimer" })).toBeInTheDocument();
  });

  it("état erreur sans erreur_le : « Clé illisible : saisissez-la de nouveau. »", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "erreur", suffixe: "wxyz", pose_le: "2026-09-20T08:00:00Z", erreur_le: null,
    });
    renderCarte();

    expect(
      await screen.findByText("Clé illisible : saisissez-la de nouveau."),
    ).toBeInTheDocument();
  });

  it("enregistrer : saisie et clic appellent poserCleMistral, champ vidé", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "aucune", suffixe: null, pose_le: null, erreur_le: null,
    });
    const poser = vi.spyOn(api, "poserCleMistral").mockResolvedValue({
      etat: "active", suffixe: "1234", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    renderCarte();
    await screen.findByText(/Aucune clé enregistrée/);

    const champ = screen.getByLabelText("Clé API Mistral");
    fireEvent.change(champ, { target: { value: "cle-test-1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await vi.waitFor(() => expect(poser).toHaveBeenCalledWith("cle-test-1234"));
    await vi.waitFor(() => expect(champ).toHaveValue(""));
  });

  it("enregistrer refusé (422 cle_mistral_invalide) : message serveur affiché", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "aucune", suffixe: null, pose_le: null, erreur_le: null,
    });
    vi.spyOn(api, "poserCleMistral").mockRejectedValue(
      new ApiError(422, "cle_mistral_invalide", "Cette clé Mistral a été refusée."),
    );
    renderCarte();

    const champ = await screen.findByLabelText("Clé API Mistral");
    fireEvent.change(champ, { target: { value: "cle-test-1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(
      await screen.findByText("Cette clé Mistral a été refusée."),
    ).toBeInTheDocument();
  });

  it("tester : compte rendu « acceptée » ; retour refusé n'affiche le message daté qu'une fois", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    const tester = vi.spyOn(api, "testerCleMistral");
    tester.mockResolvedValueOnce({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    const { unmount } = renderCarte();
    await screen.findByRole("button", { name: "Tester" });
    fireEvent.click(screen.getByRole("button", { name: "Tester" }));
    expect(await screen.findByText("Clé acceptée par Mistral.")).toBeInTheDocument();
    unmount();

    // Le test rendu "erreur" écrit déjà l'état au cache (onSuccess de
    // useTesterCleMistral) : la carte affiche le message daté depuis le
    // bloc d'état, sans qu'un second message de mutation ne double le
    // premier.
    tester.mockResolvedValueOnce({
      etat: "erreur", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z",
      erreur_le: "2026-09-25T11:00:00Z",
    });
    renderCarte();
    await screen.findByRole("button", { name: "Tester" });
    fireEvent.click(screen.getByRole("button", { name: "Tester" }));
    await screen.findByText(/refusée par Mistral le 25\/09\/2026/);
    expect(screen.getAllByText(/refusée par Mistral/)).toHaveLength(1);
  });

  it("supprimer : appelle supprimerCleMistral ; échec affiché", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "active", suffixe: "wxyz", pose_le: "2026-09-25T10:00:00Z", erreur_le: null,
    });
    const supprimer = vi.spyOn(api, "supprimerCleMistral").mockResolvedValueOnce(undefined);
    const { unmount } = renderCarte();
    await screen.findByRole("button", { name: "Supprimer" });
    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    // Supprimer coupe Mistral pour tous les conseillers : confirmé d'abord.
    const dialogue = await screen.findByRole("alertdialog");
    expect(within(dialogue).getByText(/Supprimer la clé Mistral/)).toBeInTheDocument();
    expect(supprimer).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Supprimer" }));
    await vi.waitFor(() => expect(supprimer).toHaveBeenCalledTimes(1));
    unmount();

    supprimer.mockRejectedValueOnce(new Error("boom"));
    renderCarte();
    await screen.findByRole("button", { name: "Supprimer" });
    fireEvent.click(screen.getByRole("button", { name: "Supprimer" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Supprimer" }),
    );
    expect(
      await screen.findByText("La suppression de la clé a échoué."),
    ).toBeInTheDocument();
  });

  it("sans clé posée mais avec le repli du serveur : la carte le dit", async () => {
    vi.spyOn(api, "lireCleMistral").mockResolvedValue({
      etat: "aucune", suffixe: null, pose_le: null, erreur_le: null, repli_env: true,
    });
    renderCarte();

    expect(await screen.findByText(/MISTRAL_API_KEY/)).toBeInTheDocument();
    expect(screen.queryByText(/sont désactivées/)).not.toBeInTheDocument();
  });

  it("lecteur sans le droit (403) : la carte se tait", async () => {
    const lire = vi.spyOn(api, "lireCleMistral").mockRejectedValue(
      new ApiError(403, "acces_interdit", "Accès refusé."),
    );
    const { container } = renderCarte();

    await vi.waitFor(() => expect(lire).toHaveBeenCalled());
    await vi.waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});
