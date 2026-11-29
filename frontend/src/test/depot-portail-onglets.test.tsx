/**
 * Le portail client en ONGLETS, comme les fiches clients : onglets à gauche
 * (coordonnées, pièces et dossiers, questionnaires). Un lien envoyé pour
 * récolter des pièces ou remplir un questionnaire ouvre directement le bon
 * onglet.
 *
 * Ce que ces tests tiennent : le lien DÉSIGNE le volet, une clé inconnue ne
 * désigne rien, et un volet ne montre que ce qui lui appartient.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import DepotPieces from "@/pages/DepotPieces";
import * as apiDepot from "@/lib/api-depot-public";
import type { VueDepot } from "@/lib/api-depot-public";

function vueDepot(): VueDepot {
  return {
    prenom: "Camille",
    pieces_attendues: [
      {
        type: "piece_identite",
        libelle_client: "Votre pièce d'identité en cours de validité (recto-verso)",
      },
    ],
    pieces_recues: [],
    formulaire: { coordonnees_soumises_le: null },
  };
}

function rendre(recherche = "") {
  return render(
    <MemoryRouter initialEntries={[`/depot/jeton-x${recherche}`]}>
      <Routes>
        <Route path="/depot/:jeton" element={<DepotPieces />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(apiDepot, "lireVueDepot").mockResolvedValue(vueDepot());
  // Le volet « Mes documents » lit le drive du client. Ces tests
  // mesurent l'aiguillage des volets, pas leur contenu : drive vide.
  vi.spyOn(apiDepot, "lireDriveDepot").mockResolvedValue({ elements: [] });
});

describe("Le lien ouvre son volet", () => {
  it("sans paramètre, le portail s'ouvre sur les pièces", async () => {
    /** C'est ce pour quoi il a été construit, et ce que disent les liens
     *  déjà partis : ils continuent d'ouvrir la même chose qu'hier. */
    rendre();
    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
    expect(
      screen.getByText(/Votre pièce d'identité en cours de validité/),
    ).toBeInTheDocument();
  });

  it("`?volet=coordonnees` ouvre les coordonnées, pas les pièces", async () => {
    rendre("?volet=coordonnees");
    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
    expect(
      screen.queryByText(/Votre pièce d'identité en cours de validité/),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Vos coordonnées personnelles")).toBeInTheDocument();
  });

  it("une clé HORS vocabulaire ne désigne rien", async () => {
    /** La clé vient de l'URL, donc de l'extérieur : sans ce filtre,
     *  `?volet=` ferait du contenu d'URL une navigation. */
    rendre("?volet=lcb-ft");
    expect(
      await screen.findByText(/Votre pièce d'identité en cours de validité/),
    ).toBeInTheDocument();
  });
});

describe("Aucune phrase d'accueil sous le bonjour", () => {
  it("le volet se nomme par son onglet, sans sous-titre", async () => {
    rendre("?volet=questionnaires");
    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();
    expect(
      screen.queryByText(/Répondez à vos questionnaires|Déposez ici les documents|Vérifiez vos coordonnées/),
    ).not.toBeInTheDocument();
  });
});

describe("Les trois onglets", () => {
  it("sont tous atteignables au clic", async () => {
    rendre();
    expect(await screen.findByText("Bonjour Camille,")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Coordonnées/ }));
    await waitFor(() =>
      expect(screen.getByText("Vos coordonnées personnelles")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /Pièces et dossiers/ }));
    await waitFor(() =>
      expect(
        screen.getByText(/Votre pièce d'identité en cours de validité/),
      ).toBeInTheDocument(),
    );
  });

  it("reviennent à la ligne sur un téléphone, jamais hors de l'écran", async () => {
    /** Mesuré à 390 px : la rangée DÉFILAIT
     *  (`overflow-x-auto`), `scrollWidth` 505 pour 390 de large, et
     *  « Questionnaires » naissait 99 px hors du viewport. Après
     *  défilement, « Coordonnées » se coupait à gauche : à toute position,
     *  un onglet sur trois était tronqué, sur l'écran où ce portail se lit
     *  d'abord.
     *
     *  jsdom ne met rien en page : ce test tient la DÉCISION (retour à la
     *  ligne sous `sm`, aucun défilement horizontal), la mesure de
     *  géométrie se refait au navigateur. */
    rendre();
    await screen.findByText("Bonjour Camille,");
    const rail = screen.getByRole("navigation", { name: "Sections" });
    expect(rail.className).toContain("flex-wrap");
    expect(rail.className).not.toContain("overflow-x-auto");
    // Le rail vertical du bureau ne se met pas à retourner à la ligne.
    expect(rail.className).toContain("sm:flex-col");
    expect(rail.className).toContain("sm:flex-nowrap");
  });

  it("l'onglet ouvert se dit aux lecteurs d'écran", async () => {
    /** `aria-current` et non une simple couleur : la sélection doit
     *  s'entendre autant qu'elle se voit. */
    rendre("?volet=coordonnees");
    const actif = await screen.findByRole("button", { name: /Coordonnées/ });
    expect(actif).toHaveAttribute("aria-current", "page");
    expect(
      screen.getByRole("button", { name: /Pièces et dossiers/ }),
    ).not.toHaveAttribute("aria-current");
  });
});
