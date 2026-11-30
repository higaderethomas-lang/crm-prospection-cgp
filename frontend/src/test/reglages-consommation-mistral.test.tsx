/**
 * Carte « Consommation Mistral » des Réglages : périodes, projection,
 * plafond, répartitions, mention des tarifs ; sélecteur de cabinet pour qui
 * en voit plusieurs. Vue personnelle : un conseiller ne voit que la sienne.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { CarteConsommationMistral } from "@/components/reglages/CarteConsommationMistral";
import * as api from "@/lib/api-reglages";
import type { AgregatConsommationIA, ConsommationIA } from "@/lib/api-reglages";
import { nomComplet } from "@/lib/noms";

const vide: AgregatConsommationIA = {
  appels: 0, jetons_entree: 0, jetons_sortie: 0, pages: 0, secondes_audio: 0, cout_eur_ht: 0,
};

function consommation(surcharge: Partial<ConsommationIA> = {}): ConsommationIA {
  return {
    cabinet_id: null,
    vue: "cabinet",
    cabinets: [{ id: "c1", nom: "Cabinet du Lac" }],
    jour: "2026-11-13",
    periodes: {
      aujourd_hui: { ...vide, appels: 2, jetons_entree: 1000, jetons_sortie: 200, pages: 3, cout_eur_ht: 1.5 },
      sept_jours: { ...vide, appels: 4, jetons_entree: 6000, jetons_sortie: 1200, pages: 3, cout_eur_ht: 4.25 },
      mois_en_cours: { ...vide, appels: 6, jetons_entree: 128400, jetons_sortie: 4210, pages: 3, secondes_audio: 600, cout_eur_ht: 13 },
      mois_precedent: { ...vide, appels: 1, cout_eur_ht: 2 },
    },
    par_usage: [
      { ...vide, usage: "analyse_rdv", libelle: "Analyse des rendez-vous", appels: 1, cout_eur_ht: 10 },
      { ...vide, usage: "pieces", libelle: "Lecture des pièces", appels: 5, cout_eur_ht: 3 },
    ],
    par_conseiller: [
      { ...vide, utilisateur_id: "u1", prenom: "Marie", nom: "Dupont", appels: 3, cout_eur_ht: 8 },
      { ...vide, utilisateur_id: null, prenom: null, nom: null, appels: 3, cout_eur_ht: 5 },
    ],
    par_jour: [{ jour: "2026-11-13", appels: 2, cout_eur_ht: 1.5 }],
    jours_ecoules: 13,
    jours_du_mois: 30,
    projection_mois_eur_ht: 30,
    plafond_journalier_eur_ht: 10,
    tarifs_du: "2026-10-31",
    ...surcharge,
  };
}

function renderCarte() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CarteConsommationMistral />
    </QueryClientProvider>,
  );
}

const texte = () => (document.body.textContent ?? "").replace(/[\u202f\u00a0]/g, " ");

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CarteConsommationMistral", () => {
  it("affiche les périodes, la projection, le plafond et la mention des tarifs", async () => {
    const lire = vi.spyOn(api, "lireConsommationIA").mockResolvedValue(consommation({ cabinet_id: "c1" }));
    renderCarte();

    const ligneMois = (await screen.findByText("Mois en cours")).closest("tr")!;
    const cellules = within(ligneMois).getAllByRole("cell").map((c) => c.textContent?.replace(/[\u202f\u00a0]/g, " "));
    expect(cellules).toEqual(["Mois en cours", "6", "128 400", "4 210", "3", "10", "13,00 €"]);
    expect(screen.getByText("Aujourd'hui")).toBeInTheDocument();
    expect(screen.getByText("7 derniers jours")).toBeInTheDocument();
    expect(screen.getByText("Mois précédent")).toBeInTheDocument();

    expect(texte()).toContain("Projection du mois au rythme actuel : 30,00 € HT");
    expect(texte()).toContain("13,00 € sur 13 jours, mois de 30 jours");
    expect(texte()).toContain("Plafond : 10,00 € HT par jour et par cabinet ; aujourd'hui 1,50 € (15 % du plafond)");
    expect(texte()).toContain(
      "Estimation d'après les tarifs publics Mistral au 31/10/2026 ; la facture Mistral fait foi.",
    );
    expect(screen.getByText("Analyse des rendez-vous")).toBeInTheDocument();
    expect(screen.getByText("Consommation Mistral")).toBeInTheDocument();
    expect(screen.getByText("Par conseiller, mois en cours")).toBeInTheDocument();
    expect(screen.getByText(nomComplet("Marie", "Dupont"))).toBeInTheDocument();
    expect(screen.getByText("Non attribué")).toBeInTheDocument();
    // Un seul cabinet : pas de sélecteur.
    expect(screen.queryByLabelText("Cabinet")).not.toBeInTheDocument();
    expect(lire).toHaveBeenCalledWith(null);
  });

  it("les sous-titres des répartitions sont des intertitres de l'échelle (typo-section-title)", async () => {
    vi.spyOn(api, "lireConsommationIA").mockResolvedValue(consommation({ cabinet_id: "c1" }));
    renderCarte();
    for (const nom of ["Par usage, mois en cours", "Par conseiller, mois en cours"]) {
      const titre = await screen.findByRole("heading", { level: 3, name: nom });
      expect(titre.className).toBe("typo-section-title");
    }
  });

  it("plusieurs cabinets : sélecteur, et le plafond ne se rapporte pas à la somme", async () => {
    vi.spyOn(api, "lireConsommationIA").mockResolvedValue(
      consommation({ cabinets: [{ id: "c1", nom: "Cabinet du Lac" }, { id: "c2", nom: "Cabinet du Port" }] }),
    );
    renderCarte();

    expect(await screen.findByLabelText("Cabinet")).toBeInTheDocument();
    expect(texte()).toContain("Plafond : 10,00 € HT par jour et par cabinet.");
    expect(texte()).not.toContain("% du plafond");
  });

  it("vue personnelle : « Votre consommation », ni ventilation par conseiller ni part du plafond", async () => {
    vi.spyOn(api, "lireConsommationIA").mockResolvedValue(
      // Une ventilation reçue par erreur ne s'affiche pas non plus.
      consommation({ cabinet_id: "c1", vue: "personnelle" }),
    );
    renderCarte();

    expect(await screen.findByText("Votre consommation Mistral")).toBeInTheDocument();
    expect(texte()).toContain("Vos appels seulement");
    expect(screen.queryByText("Par conseiller, mois en cours")).not.toBeInTheDocument();
    expect(screen.queryByText(nomComplet("Marie", "Dupont"))).not.toBeInTheDocument();
    expect(screen.queryByText("Non attribué")).not.toBeInTheDocument();
    expect(screen.getByText("Par usage, mois en cours")).toBeInTheDocument();
    // Le plafond est celui du cabinet : sa part ne se rapporte pas à ses seuls appels.
    expect(texte()).toContain("Plafond : 10,00 € HT par jour et par cabinet.");
    expect(texte()).not.toContain("% du plafond");
  });

  it("panne de chargement : message et Réessayer", async () => {
    vi.spyOn(api, "lireConsommationIA").mockRejectedValue(new Error("réseau"));
    renderCarte();
    expect(await screen.findByText("La consommation n'a pas pu être chargée.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Réessayer" })).toBeInTheDocument();
  });
});
