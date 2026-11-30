/**
 * Écran Réglages personnels : le rail secondaire de rubriques range chaque
 * carte existante derrière une entrée, une par onglet.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";

import Reglages from "@/pages/Reglages";
import * as api from "@/lib/api-reglages";
import * as apiMoi from "@/lib/api";
import * as apiBilan from "@/lib/api-bilan";
import * as apiYousign from "@/lib/api-yousign";

/** L'URL courante du MemoryRouter, pour lire `rubrique=` après un geste. */
function SondeUrl() {
  const location = useLocation();
  return <div data-testid="url">{location.pathname + location.search}</div>;
}

/** Un lien interne qui navigue SANS remonter `Reglages` (même instance de
 *  route, seule l'URL change) : reproduit une navigation venant d'un autre
 *  écran du produit, pas d'un clic sur le rail ou un `TabsTrigger`. */
function LienInterne({ to }: { to: string }) {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => navigate(to)}>
      lien de test
    </button>
  );
}

/** Défaut : onglet Compte, rubrique Signature électronique. */
function renderPage(route = "/reglages?rubrique=signature-electronique") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <Reglages />
        <SondeUrl />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  // La page porte plusieurs sections : la boîte Google, les mails de
  // rendez-vous, les seuils LCB-FT, les hypothèses du bilan et le compte
  // Yousign. Aucun test d'ici ne les juge, chacune a son fichier,
  // mais elles montent avec la page. Leurs lectures restent EN ATTENTE,
  // jamais résolues : une section servie poserait ses propres boutons
  // « Enregistrer », et les sélecteurs deviendraient ambigus.
  vi.spyOn(api, "lireStatutBoiteGoogle").mockReturnValue(new Promise(() => {}));
  vi.spyOn(api, "lireReglagesMailsRdv").mockReturnValue(new Promise(() => {}));
  vi.spyOn(apiBilan, "lireReferentielBilan").mockReturnValue(new Promise(() => {}));
  vi.spyOn(api, "lireSeuilsLcbft").mockReturnValue(new Promise(() => {}));
  vi.spyOn(apiYousign, "lireCompteYousign").mockReturnValue(new Promise(() => {}));
  // Non-Master par défaut, et laissé EN ATTENTE : une carte réservée à un
  // rôle ne monte pas tant que le rôle n'est pas connu.
  vi.spyOn(apiMoi, "moi").mockReturnValue(new Promise(() => {}));
  // Les cartes de la rubrique « Clés API » : en attente, comme les autres.
  vi.spyOn(api, "lireCleMistral").mockReturnValue(new Promise(() => {}));
  vi.spyOn(api, "lireConsommationIA").mockReturnValue(new Promise(() => {}));
});

describe("Reglages, rail des rubriques", () => {
  it("onglet Compte : rail « Mon compte », entrées dans l'ordre", () => {
    renderPage("/reglages?section=compte");
    const rail = screen.getByRole("navigation", { name: "Rubriques des réglages" });
    expect(within(rail).getByText("Mon compte")).toBeInTheDocument();
    expect(within(rail).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Mot de passe", "Signature électronique", "Clés API",
    ]);
  });

  it("onglet Mails : rail « Mes e-mails », entrées dans l'ordre", () => {
    renderPage("/reglages?section=mails");
    const rail = screen.getByRole("navigation", { name: "Rubriques des réglages" });
    expect(within(rail).getByText("Mes e-mails")).toBeInTheDocument();
    expect(within(rail).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Boîte d'envoi Gmail", "Signature", "Modèles de mails",
    ]);
  });

  it("onglet Cabinet : rail « Le cabinet », entrées dans l'ordre", () => {
    renderPage("/reglages?section=cabinet");
    const rail = screen.getByRole("navigation", { name: "Rubriques des réglages" });
    expect(within(rail).getByText("Le cabinet")).toBeInTheDocument();
    expect(within(rail).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Seuils LCB-FT", "Hypothèses du bilan",
    ]);
  });

  it("/reglages sans paramètre : Compte, Mot de passe actif, carte Mot de passe visible", async () => {
    renderPage("/reglages");
    const rail = screen.getByRole("navigation", { name: "Rubriques des réglages" });
    expect(
      within(rail).getByRole("button", { name: "Mot de passe" }),
    ).toHaveAttribute("aria-current", "page");
    expect(
      await screen.findByRole("heading", { name: "Mot de passe" }),
    ).toBeInTheDocument();
  });

  it("clic sur « Signature électronique » : carte du compte Yousign, URL avec rubrique=signature-electronique", async () => {
    vi.spyOn(apiYousign, "lireCompteYousign").mockReturnValue(new Promise(() => {}));
    renderPage("/reglages");
    fireEvent.click(screen.getByRole("button", { name: "Signature électronique" }));
    expect(
      await screen.findByRole("heading", { name: "Signature électronique" }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("url")).toHaveTextContent(/rubrique=signature-electronique/),
    );
  });

  it("lien profond ?section=compte&rubrique=signature-electronique : entrée active, carte visible", async () => {
    vi.spyOn(apiYousign, "lireCompteYousign").mockReturnValue(new Promise(() => {}));
    renderPage("/reglages?section=compte&rubrique=signature-electronique");
    const rail = screen.getByRole("navigation", { name: "Rubriques des réglages" });
    expect(
      within(rail).getByRole("button", { name: "Signature électronique" }),
    ).toHaveAttribute("aria-current", "page");
    expect(
      await screen.findByRole("heading", { name: "Signature électronique" }),
    ).toBeInTheDocument();
  });

  it("rubrique inconnue : repli sur la première rubrique de l'onglet", async () => {
    renderPage("/reglages?section=compte&rubrique=xyz");
    const rail = screen.getByRole("navigation", { name: "Rubriques des réglages" });
    expect(
      within(rail).getByRole("button", { name: "Mot de passe" }),
    ).toHaveAttribute("aria-current", "page");
    expect(
      await screen.findByRole("heading", { name: "Mot de passe" }),
    ).toBeInTheDocument();
  });

  it("changer d'onglet remet la première rubrique du nouvel onglet", async () => {
    renderPage("/reglages?section=compte&rubrique=signature-electronique");
    // Radix active un TabsTrigger au `mousedown` (roving focus), pas au
    // `click` (même patron que admin-gamme.test.tsx).
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Mails" }));
    const rail = await screen.findByRole("navigation", { name: "Rubriques des réglages" });
    expect(
      within(rail).getByRole("button", { name: "Boîte d'envoi Gmail" }),
    ).toHaveAttribute("aria-current", "page");
    await waitFor(() =>
      expect(screen.getByTestId("url")).toHaveTextContent(/rubrique=boite-gmail/),
    );
  });

  /* Une navigation interne qui ne
     nomme QUE la section (lien `?section=mails` sans `?rubrique=`, par
     exemple posé depuis un autre écran) laissait `rubrique` à la valeur de
     l'ONGLET PRÉCÉDENT (`cles-api`, absent des entrées de Mails) : le rail
     n'avait plus d'entrée active et la colonne de droite restait vide. */
  it("navigation interne vers ?section=mails sans rubrique : Boîte d'envoi Gmail active et visible", async () => {
    vi.spyOn(api, "lireStatutBoiteGoogle").mockResolvedValue({
      connectee: false, adresse: null, configuree: true, envois_actifs: false,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/reglages?section=compte&rubrique=signature-electronique"]}>
          <Reglages />
          <LienInterne to="/reglages?section=mails" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "lien de test" }));

    const rail = await screen.findByRole("navigation", { name: "Rubriques des réglages" });
    expect(
      within(rail).getByRole("button", { name: "Boîte d'envoi Gmail" }),
    ).toHaveAttribute("aria-current", "page");
    expect(await screen.findByRole("button", { name: "Connecter" })).toBeInTheDocument();
  });

  it("?section=mails&rubrique=modeles : carte Modèles visible, Signature absente", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue({
      signature: {
        texte: "Wilfrid BOUVIER", personnalisee: false, html: "Wilfrid BOUVIER",
        structuree: null, mentions_cabinet: "",
      },
      variables: [],
      modeles: [
        {
          cle: "r0", libelle: "Confirmation du R0 (bilan patrimonial)",
          objet: "Bilan patrimonial", corps: "Bonjour.",
          personnalise: false, maj_le: null,
        },
      ],
    });
    renderPage("/reglages?section=mails&rubrique=modeles");
    expect(await screen.findByRole("heading", { name: "Modèles de mails" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Signature de mail" })).not.toBeInTheDocument();
  });
});

describe("Reglages, rubrique « Clés API »", () => {
  const moiDe = (champs: Partial<apiMoi.Moi>): apiMoi.Moi => ({
    id: "u1", email: "conseiller@exemple.fr", nom: "Martin", prenom: "Claire",
    role_global: null, ...champs,
  });

  it("qui peut régler l'IA voit la clé Mistral et la consommation", async () => {
    vi.spyOn(apiMoi, "moi").mockResolvedValue(moiDe({ peut_regler_ia: true }));
    renderPage("/reglages?section=compte&rubrique=cles-api");
    expect((await screen.findAllByText("Clé API Mistral")).length).toBeGreaterThan(0);
    expect(api.lireCleMistral).toHaveBeenCalled();
    expect(api.lireConsommationIA).toHaveBeenCalled();
  });

  it("sans le droit : la consommation seule, la carte de la clé absente", async () => {
    vi.spyOn(apiMoi, "moi").mockResolvedValue(moiDe({ peut_regler_ia: false }));
    renderPage("/reglages?section=compte&rubrique=cles-api");
    await waitFor(() => expect(api.lireConsommationIA).toHaveBeenCalled());
    await waitFor(() => expect(apiMoi.moi).toHaveBeenCalled());
    expect(screen.queryByText("Clé API Mistral")).not.toBeInTheDocument();
    expect(api.lireCleMistral).not.toHaveBeenCalled();
  });
});
