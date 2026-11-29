/**
 * Le drive du client sur son portail.
 *
 * Le composant RANGE et NOMME, il n'autorise pas : la liste blanche vit au
 * serveur, parce qu'un filtre d'écran se contourne en lisant l'API. Ces tests
 * tiennent donc l'affichage, pas la sécurité - elle est tenue côté back.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import DriveDepot from "@/components/depot/DriveDepot";
import * as api from "@/lib/api-depot-public";
import type { LigneDriveDepot } from "@/lib/api-depot-public";

function ligne(surcharge: Partial<LigneDriveDepot> = {}): LigneDriveDepot {
  return {
    categorie: "document",
    id: "d1",
    libelle: "Document d'entrée en relation",
    date: "2026-08-24",
    ...surcharge,
  };
}

function rendre(elements: LigneDriveDepot[]) {
  vi.spyOn(api, "lireDriveDepot").mockResolvedValue({ elements });
  return render(<DriveDepot jeton="jeton-x" />);
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("Le drive du client", () => {
  it("range chaque ligne sous sa famille", async () => {
    rendre([
      ligne(),
      ligne({ categorie: "piece", id: "p1", libelle: "carte-identite.pdf" }),
    ]);
    expect(await screen.findByText("Documents de votre conseiller")).toBeInTheDocument();
    expect(screen.getByText("Vos pièces déposées")).toBeInTheDocument();
  });

  it("chaque ligne se télécharge par un GESTE, plus par un lien vers l'API", async () => {
    /** LE FETCH SERT À JUGER L'ÉCHEC. Le portail n'a pas de session à porter
     *  (aucun en-tête `Authorization`, le jeton est dans l'URL), mais la
     *  réponse n'est PAS toujours un fichier : une erreur JSON s'afficherait
     *  en texte nu à un client final dans un onglet neuf
     *  (`{"code":"questionnaire_indisponible",...}` sous une lettre de
     *  mission). Le portail suit la règle générale : « rien ne s'ouvre, rien
     *  ne navigue ». */
    vi.spyOn(api, "telechargerDuDriveDepot").mockResolvedValue(undefined);
    rendre([ligne()]);
    const bouton = await screen.findByRole("button", { name: /Télécharger/ });
    expect(screen.queryByRole("link", { name: /Ouvrir/ })).toBeNull();
    fireEvent.click(bouton);
    await waitFor(() =>
      expect(api.telechargerDuDriveDepot).toHaveBeenCalledWith(
        expect.any(String),
        expect.objectContaining({ id: "d1" }),
      ),
    );
  });

  it("un téléchargement refusé s'écrit SOUS SA LIGNE", async () => {
    /** Le portail est la seule surface sans compte du produit : celui qui la
     *  lit n'a personne à appeler. Le message doit donc exister, et dire QUEL
     *  document a échoué quand la liste en compte dix. */
    vi.spyOn(api, "telechargerDuDriveDepot").mockRejectedValue(
      new Error("réseau coupé"),
    );
    rendre([ligne()]);
    fireEvent.click(await screen.findByRole("button", { name: /Télécharger/ }));
    expect(
      await screen.findByText(/n'a pas pu être téléchargé/),
    ).toBeInTheDocument();
  });

  it("MUET quand il est vide", async () => {
    /** Un client qui n'a encore ni document ni questionnaire validé n'a pas
     *  besoin d'une carte qui lui dit qu'il n'a rien. */
    const { container } = rendre([]);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("un échec de chargement n'empêche pas de déposer ses pièces", async () => {
    /** La page garde son geste principal : l'échec se dit, il ne bloque
     *  pas. */
    vi.spyOn(api, "lireDriveDepot").mockRejectedValue(new Error("panne"));
    render(<DriveDepot jeton="jeton-x" />);
    expect(
      await screen.findByText(/Vos documents n'ont pas pu être chargés/),
    ).toBeInTheDocument();
  });

  it("le libellé s'enroule, il ne se coupe pas", async () => {
    /* La colonne du libellé fait 283 px en 1440 et 113 px en 390 : les lignes
       d'un drive finiraient en points de suspension sur un téléphone. Le
       serveur départage deux lignes jumelles par un qualificatif de fin de
       libellé : c'est le mot qui les distingue qui disparaîtrait le premier
       (« Questionnaire risque et capacité · Contra... », deux fois). */
    rendre([
      ligne({
        categorie: "questionnaire",
        id: "q1",
        libelle: "Questionnaire risque et capacité · Contrat 1",
      }),
    ]);
    const libelle = await screen.findByText(
      "Questionnaire risque et capacité · Contrat 1",
    );
    expect(libelle.className).not.toContain("truncate");
  });
});
