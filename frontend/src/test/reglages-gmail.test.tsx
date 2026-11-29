/**
 * La carte « Boîte d'envoi Gmail » des Réglages :
 * connexion OAuth (le back rend l'URL, le front y envoie le navigateur),
 * retour /reglages?google=<motif>, déconnexion, installation non
 * configurée dite calmement.
 */
import { afterEach, describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import Reglages from "@/pages/Reglages";
import { ApiError } from "@/lib/api";
import * as apiMoi from "@/lib/api";
import * as apiReglages from "@/lib/api-reglages";
import * as apiBilan from "@/lib/api-bilan";


/** L'URL courante du MemoryRouter, pour vérifier le nettoyage du motif. */
function SondeUrl() {
  const location = useLocation();
  return <div data-testid="url">{location.pathname + location.search}</div>;
}

/**
 * `?section=mails` PAR DÉFAUT : la page
 * s'ouvre en trois onglets et la boîte d'envoi vit dans le deuxième. Sans
 * lui, les tests d'ici jugeraient un onglet Compte où la carte n'est même pas
 * montée. Les trois cas de retour OAuth, eux, passent `?google=<motif>` NU :
 * c'est exactement l'URL que le back compose, et le fait qu'elle ouvre le bon
 * onglet est précisément ce qu'ils vérifient.
 */
function renderReglages(routeInitiale = "/reglages?section=mails") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[routeInitiale]}>
        <Reglages />
        <SondeUrl />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  // Les autres sections de la page (mails de rendez-vous, réglages du
  // cabinet) montent avec elle et n'ont rien à voir avec la boîte
  // Gmail. Lectures laissées EN ATTENTE : servies, elles poseraient leurs
  // propres boutons dans un écran dont les tests d'ici cherchent les
  // libellés à la page entière.
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockReturnValue(new Promise(() => {}));
  /* La carte des hypothèses du bilan monte avec la page, et lit le
     référentiel : sans ce double, l'appel part pour de bon. */
  vi.spyOn(apiBilan, "lireReferentielBilan").mockReturnValue(new Promise(() => {}));
  // Le rail lit `/moi` à la racine de la page, pour la garde
  // Master de la carte Mistral : sans ce double, l'appel part pour de bon.
  vi.spyOn(apiMoi, "moi").mockReturnValue(new Promise(() => {}));
});

afterEach(() => {
  // Le stub de `location` (test de connexion) ne doit jamais fuir vers
  // les tests suivants ni les autres fichiers.
  vi.unstubAllGlobals();
});

describe("CarteBoiteGmail", () => {
  it("non connectée : le bouton part chez Google avec l'URL du back", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });
    const demarrer = vi
      .spyOn(apiReglages, "demarrerConnexionGoogle")
      .mockResolvedValue({ url_autorisation: "https://accounts.google.com/o/oauth2/x" });
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });

    renderReglages();
    fireEvent.click(
      await screen.findByRole("button", { name: "Connecter" }),
    );

    await waitFor(() => expect(demarrer).toHaveBeenCalled());
    await waitFor(() =>
      expect(assign).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2/x"),
    );
  });

  it("connectée : l'adresse s'affiche et Déconnecter oublie la boîte", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true, envois_actifs: false,
    });
    const deconnecter = vi
      .spyOn(apiReglages, "deconnecterBoiteGoogle")
      .mockResolvedValue(undefined);

    renderReglages();
    expect(await screen.findByText("cgp@cabinet.test")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Déconnecter" }));
    // La confirmation d'abord, la boîte n'est pas encore oubliée.
    const dialogue = await screen.findByRole("alertdialog");
    expect(within(dialogue).getByText(/Déconnecter la boîte Gmail/)).toBeInTheDocument();
    expect(deconnecter).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Déconnecter" }));
    await waitFor(() => expect(deconnecter).toHaveBeenCalled());
  });

  it("retour ?google=ok : le motif se lit dans la carte, et quitte l'URL", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true, envois_actifs: false,
    });
    renderReglages("/reglages?google=ok");
    /* DANS LA CARTE, pas en toast (aucun Toaster n'est monté) : sinon le
       conseiller reviendrait de chez Google sans savoir si la connexion a
       abouti. */
    expect(await screen.findByText("Compte Google connecté.")).toBeInTheDocument();
    // Le motif ne rejoue pas à chaque re-rendu et ne survit pas à un
    // partage de lien : URL nettoyée.
    await waitFor(() =>
      expect(screen.getByTestId("url")).toHaveTextContent(/^\/reglages$/),
    );
  });

  it("retour ?google=<motif inconnu> : repli sur le message générique", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });
    renderReglages("/reglages?google=motif-imprevu");
    expect(
      await screen.findByText("La connexion à Google a échoué : réessayez."),
    ).toBeInTheDocument();
  });

  it("retour ?google=refus : le refus de Google est dit en clair", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });
    renderReglages("/reglages?google=refus");
    expect(
      await screen.findByText(
        "Autorisation refusée par Google : le compte n'a pas été connecté.",
      ),
    ).toBeInTheDocument();
  });

  it("retour ?google=autre_adresse : la boîte d'une autre adresse est refusée", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });
    renderReglages("/reglages?google=autre_adresse");
    expect(
      await screen.findByText(
        "Boîte Google refusée : son adresse est différente de celle de votre compte. Connectez la boîte de l'adresse avec laquelle vous vous connectez à l'application.",
      ),
    ).toBeInTheDocument();
  });

  it("installation non configurée : message calme, JAMAIS de bouton", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: false, envois_actifs: false,
    });
    renderReglages();
    expect(
      await screen.findByText(/pas configuré sur cette installation/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Connecter" }),
    ).not.toBeInTheDocument();
  });
});

describe("GuideConnexionGoogle", () => {
  it("non connectée : le guide accompagne le bouton, ses quatre étapes montées", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });
    renderReglages();

    expect(await screen.findByText("Google affiche un avertissement")).toBeInTheDocument();
    expect(screen.getByText("Poursuivez")).toBeInTheDocument();
    expect(screen.getByText("Choisissez votre boîte email")).toBeInTheDocument();
    expect(screen.getByText("Autorisez l'envoi et Google Drive")).toBeInTheDocument();
  });

  it("connectée sans Google Drive : la carte le dit et propose de reconnecter (supports R1 / R2 en PowerPoint d'ici là)", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true, envois_actifs: false, drive_autorise: false,
    });
    const demarrer = vi.spyOn(apiReglages, "demarrerConnexionGoogle").mockResolvedValue({ url_autorisation: "https://accounts.google.test/o" });
    vi.stubGlobal("location", { ...window.location, assign: vi.fn() });
    renderReglages();
    expect(await screen.findByTestId("badge-drive")).toHaveTextContent("Google Drive à autoriser");
    const consigne = screen.getByTestId("drive-a-reconnecter");
    expect(consigne).toHaveTextContent("se téléchargent en PowerPoint");
    fireEvent.click(within(consigne).getByRole("button", { name: "Reconnecter" }));
    await waitFor(() => expect(demarrer).toHaveBeenCalled());
    vi.unstubAllGlobals();
  });

  it("connectée avec Google Drive : le badge le dit, sans consigne", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true, envois_actifs: false, drive_autorise: true,
    });
    renderReglages();
    expect(await screen.findByTestId("badge-drive")).toHaveTextContent("Google Drive autorisé");
    expect(screen.queryByTestId("drive-a-reconnecter")).toBeNull();
  });

  it("connectée, Drive inconnu (serveur muet) : ni badge ni consigne", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true, envois_actifs: false, drive_autorise: null,
    });
    renderReglages();
    expect(await screen.findByText("cgp@cabinet.test")).toBeInTheDocument();
    expect(screen.queryByTestId("badge-drive")).toBeNull();
  });

  it("connectée : le guide disparaît, il n'a plus rien à expliquer", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true, envois_actifs: false,
    });
    renderReglages();

    expect(await screen.findByText("cgp@cabinet.test")).toBeInTheDocument();
    expect(screen.queryByText("Google affiche un avertissement")).not.toBeInTheDocument();
  });

  it("installation non configurée : pas de guide, la connexion n'est pas ouverte", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: false, envois_actifs: false,
    });
    renderReglages();

    await screen.findByText(/pas configuré sur cette installation/);
    expect(screen.queryByText("Google affiche un avertissement")).not.toBeInTheDocument();
  });
});

describe("Interrupteur d'envoi", () => {
  it("connectée mais envois coupés : badge Désactivé, le toggle active", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true,
      envois_actifs: false,
    });
    const activer = vi
      .spyOn(apiReglages, "activerEnvoisGoogle")
      .mockResolvedValue(undefined);

    renderReglages();
    expect(await screen.findByText("Désactivé")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Envoi des emails programmés" }));

    await waitFor(() => expect(activer).toHaveBeenCalled());
  });

  it("envois actifs : badge Activé, le toggle désactive", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true,
      envois_actifs: true,
    });
    const couper = vi
      .spyOn(apiReglages, "couperEnvoisGoogle")
      .mockResolvedValue(undefined);

    renderReglages();
    expect(await screen.findByText("Activé")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Envoi des emails programmés" }));

    // Couper TOUS les envois se confirme ; l'activation, non.
    const dialogue = await screen.findByRole("alertdialog");
    expect(within(dialogue).getByText(/Couper les envois programmés/)).toBeInTheDocument();
    expect(couper).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Couper" }));
    await waitFor(() => expect(couper).toHaveBeenCalled());
  });

  it("coupure annulée : rien ne part, les envois restent actifs", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true,
      envois_actifs: true,
    });
    const couper = vi
      .spyOn(apiReglages, "couperEnvoisGoogle")
      .mockResolvedValue(undefined);

    renderReglages();
    fireEvent.click(await screen.findByRole("switch", { name: "Envoi des emails programmés" }));
    const dialogue = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialogue).getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(couper).not.toHaveBeenCalled();
    expect(screen.getByRole("switch", { name: "Envoi des emails programmés" }))
      .toHaveAttribute("data-state", "checked");
  });

  it("non connectée : aucun interrupteur, il n'y a rien à activer", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });

    renderReglages();
    await screen.findByRole("button", { name: "Connecter" });
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
  });

  it("activation en échec : le message d'erreur s'affiche", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true,
      envois_actifs: false,
    });
    vi.spyOn(apiReglages, "activerEnvoisGoogle").mockRejectedValue(
      new ApiError(409, "google_non_connectee", "Boîte non connectée."),
    );

    renderReglages();
    fireEvent.click(await screen.findByRole("switch", { name: "Envoi des emails programmés" }));

    expect(await screen.findByText("Boîte non connectée.")).toBeInTheDocument();
  });

  it("coupure en échec : le message d'erreur s'affiche", async () => {
    vi.spyOn(apiReglages, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: true, adresse: "cgp@cabinet.test", configuree: true,
      envois_actifs: true,
    });
    vi.spyOn(apiReglages, "couperEnvoisGoogle").mockRejectedValue(
      new ApiError(409, "google_non_connectee", "Boîte non connectée."),
    );

    renderReglages();
    fireEvent.click(await screen.findByRole("switch", { name: "Envoi des emails programmés" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Couper" }),
    );

    expect(await screen.findByText("Boîte non connectée.")).toBeInTheDocument();
  });
});
