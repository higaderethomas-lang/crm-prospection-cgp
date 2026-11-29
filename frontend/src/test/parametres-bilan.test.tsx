/**
 * Réglages : les hypothèses de calcul du bilan s'affichent ET se modifient.
 *
 * `PUT /reglages/parametres-bilan` existe côté serveur ; un écran doit
 * l'appeler : « toutes les hypothèses de calcul doivent être affichées et
 * modifiables, jamais cachées dans le code », et « affichées sans être
 * modifiables, elles seraient cachées derrière un déploiement ».
 *
 * CE QUE CE FICHIER PROUVE : que la carte liste les hypothèses servies,
 * qu'elle n'envoie QUE ce qui a bougé, qu'un champ vidé efface la surcharge,
 * et qu'un refus s'écrit à l'endroit du geste.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";

import { CarteParametresBilan } from "@/components/reglages/CarteParametresBilan";
import { ApiError } from "@/lib/api-core";
import { enregistrerParametresBilan } from "@/lib/api-reglages";
import { lireReferentielBilan } from "@/lib/api-bilan";

vi.mock("@/lib/api-reglages", async (importer) => ({
  ...(await importer<typeof import("@/lib/api-reglages")>()),
  enregistrerParametresBilan: vi.fn(),
}));
vi.mock("@/lib/api-bilan", async (importer) => ({
  ...(await importer<typeof import("@/lib/api-bilan")>()),
  lireReferentielBilan: vi.fn(),
}));

/* La forme réelle de `GET /referentiel/bilan`, réduite aux deux champs que
   cette carte lit : le vocabulaire ne l'intéresse pas. */
const REPONSE = {
  parametres: { retraite: { rendement_annuel_pct: 3, rendement_restitution_pct: 2 } },
  hypotheses: [
    {
      cle: "retraite.rendement_annuel_pct",
      libelle: "Rendement annuel pendant la constitution (%)",
      valeur: 3,
      defaut: 3,
    },
    {
      cle: "retraite.rendement_restitution_pct",
      libelle: "Rendement annuel pendant la retraite (%)",
      valeur: 2,
      defaut: 2,
    },
  ],
  modifiable: true,
  cabinet_nom: "Fabre Patrimoine",
};

function afficher() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CarteParametresBilan />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  /* Sans ce nettoyage, le compte d'appels s'ajoute d'un test à l'autre et
     « rien n'a bougé donc rien ne part » se lit comme deux appels. */
  vi.clearAllMocks();
  vi.mocked(lireReferentielBilan).mockResolvedValue(REPONSE as never);
  vi.mocked(enregistrerParametresBilan).mockResolvedValue(REPONSE as never);
});

describe("Carte des hypothèses du bilan", () => {
  it("la marque nomme le cabinet réglé", async () => {
    afficher();
    expect(await screen.findByText("Tout le cabinet : Fabre Patrimoine")).toBeInTheDocument();
  });

  it("affiche chaque hypothèse servie, à sa valeur du cabinet", async () => {
    afficher();
    expect(
      await screen.findByLabelText("Rendement annuel pendant la constitution (%)"),
    ).toHaveValue("3");
    expect(
      screen.getByLabelText("Rendement annuel pendant la retraite (%)"),
    ).toHaveValue("2");
  });

  it("n'envoie QUE l'hypothèse modifiée, en deux niveaux", async () => {
    /** Envoyer le jeu complet figerait chez ce cabinet les valeurs du jour où
     *  il a ouvert l'écran : une valeur de loi de finances corrigée plus tard
     *  dans le code ne le rattraperait jamais. */
    afficher();
    const champ = await screen.findByLabelText(
      "Rendement annuel pendant la constitution (%)",
    );
    fireEvent.change(champ, { target: { value: "4.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(enregistrerParametresBilan).toHaveBeenCalledWith({
        retraite: { rendement_annuel_pct: 4.5 },
      }),
    );
  });

  it("un champ vidé efface la surcharge et rend l'hypothèse à son défaut", async () => {
    /** Le seul chemin de retour en arrière : sans lui, une hypothèse réglée
     *  une fois resterait figée chez ce cabinet pour toujours. */
    afficher();
    const champ = await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    fireEvent.change(champ, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(enregistrerParametresBilan).toHaveBeenCalledWith({
        retraite: { rendement_restitution_pct: null },
      }),
    );
  });

  it("dit le défaut par le champ, jamais par une phrase sous lui", async () => {
    /** Aucun métacommentaire à l'écran : le `placeholder` montre où le champ
     *  revient à l'instant où il est vide, là où un sous-titre gris
     *  l'expliquerait en permanence. */
    afficher();
    const champ = await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    expect(champ).toHaveAttribute("placeholder", "2");
    expect(screen.queryByText(/Défaut :/)).toBeNull();
  });

  it("ne part pas quand rien n'a bougé, et le dit", async () => {
    /** UN NON-ÉVÉNEMENT SE DIT : rien ne change à l'écran quand aucune
     *  hypothèse n'a bougé, et le bouton aurait l'air cassé. */
    afficher();
    await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(
      await screen.findByText("Aucune hypothèse modifiée."),
    ).toBeInTheDocument();
    expect(enregistrerParametresBilan).not.toHaveBeenCalled();
  });

  /* Non-régression : l'enregistrement d'une hypothèse laisse une trace à
     l'écran. La valeur part, le serveur l'accepte, elle est bien relue après
     rechargement - et rien ne bougerait sans compte rendu, puisque le champ
     affiche déjà ce que le conseiller vient de taper. Pire : le NON-événement
     parlerait (« Aucune hypothèse modifiée. ») quand l'événement se tairait. */
  it("un enregistrement réel accuse réception sur le bouton", async () => {
    afficher();
    const champ = await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    fireEvent.change(champ, { target: { value: "2.5" } });
    const bouton = screen.getByRole("button", { name: "Enregistrer" });
    fireEvent.click(bouton);
    await waitFor(() =>
      expect(bouton.querySelector("svg.lucide-check")).not.toBeNull(),
    );
  });

  it("rien n'a bougé : la phrase, mais PAS le check", async () => {
    /** Le check dirait « enregistré » sur un geste qui n'a rien enregistré :
     *  c'est la convention `false` de `BoutonGeste`. */
    afficher();
    await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    const bouton = screen.getByRole("button", { name: "Enregistrer" });
    fireEvent.click(bouton);
    expect(await screen.findByText("Aucune hypothèse modifiée.")).toBeInTheDocument();
    expect(bouton.querySelector("svg.lucide-check")).toBeNull();
  });

  it("un refus n'accuse pas réception", async () => {
    /** Un check sur un enregistrement refusé ferait croire au conseiller que
     *  son hypothèse est en base. */
    vi.mocked(enregistrerParametresBilan).mockRejectedValue(
      new ApiError(422, "champs_invalides", "Valeurs refusées.", {
        "retraite.rendement_restitution_pct": "nombre attendu",
      }),
    );
    afficher();
    const champ = await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    fireEvent.change(champ, { target: { value: "7" } });
    const bouton = screen.getByRole("button", { name: "Enregistrer" });
    fireEvent.click(bouton);
    await screen.findByText(/Rendement annuel pendant la retraite/);
    expect(bouton.querySelector("svg.lucide-check")).toBeNull();
  });

  it("un refus s'écrit à l'endroit du geste, avec le libellé du champ", async () => {
    /** Aucun hôte de toast n'est monté : sans compte
     *  rendu, un 422 ne laisserait rien à l'écran. Et le 422 pointe le CHEMIN
     *  de l'hypothèse : c'est ici qu'on sait comment il s'appelle à l'écran,
     *  sans quoi le conseiller lirait « retraite.rendement_restitution_pct ». */
    vi.mocked(enregistrerParametresBilan).mockRejectedValue(
      new ApiError(422, "champs_invalides", "Valeurs refusées.", {
        "retraite.rendement_restitution_pct": "nombre attendu",
      }),
    );
    afficher();
    const champ = await screen.findByLabelText("Rendement annuel pendant la retraite (%)");
    fireEvent.change(champ, { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(
      await screen.findByText(/Rendement annuel pendant la retraite/),
    ).toBeInTheDocument();
  });
});
