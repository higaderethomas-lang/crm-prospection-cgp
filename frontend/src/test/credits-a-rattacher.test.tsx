/**
 * Le bloc Crédits DIT ce qui lui manque.
 *
 * Cas d'origine : le crédit de la résidence principale remontait dans les
 * crédits en cours, pas celui de l'investissement locatif.
 *
 * Le rattachement ne se proposait que DANS la bulle du bien, et les bulles
 * sont repliées par défaut : le lien existait, personne ne
 * le voyait. Un crédit resté sur son bien ne compte alors ni dans le passif,
 * ni dans les mensualités, ni dans les deux taux d'endettement - trois
 * chiffres faux, et rien à l'écran pour le dire.
 *
 * Il se propose donc AUSSI dans le bloc Crédits, là où le manque se
 * remarque.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { BlocCredits } from "@/components/crm/BlocCredits";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

/* Le référentiel : le bloc ne rend rien sans lui (ses taux décident du
   seuil d'endettement). Réduit à ce que la synthèse lit. */
const REFERENTIEL = {
  parametres: {
    endettement: {
      seuil_max_pct: 35,
      ponderation_locative_pct: 70,
      ecart_crd_alerte_pct: 5,
    },
  },
} as unknown as ReferentielBilan;

function afficher(
  biensARattacher: { id: string; libelle: string; montant: number }[],
  onRattacher = vi.fn(),
) {
  render(
    <BlocCredits
      credits={[]}
      biens={[]}
      personnes={[{ cle: "personne1", libelle: "Bernard" }]}
      referentiel={REFERENTIEL}
      revenus={{ netRecurrent: 0, netLocatif: 0 }}
      onChange={vi.fn()}
      biensARattacher={biensARattacher}
      onRattacher={onRattacher}
    />,
  );
  return onRattacher;
}

describe("Les crédits restés sur leur bien", () => {
  it("le bloc les NOMME, avec leur montant", () => {
    afficher([{ id: "bien:1", libelle: "Appart Toulouse", montant: 20000 }]);

    expect(
      screen.getByRole("button", { name: /Rattacher Appart Toulouse/ }),
    ).toBeInTheDocument();
    // Et il dit POURQUOI ça compte : le bandeau ne le compte pas.
    expect(
      screen.getByText("Crédit hors bloc, non compté :"),
    ).toBeInTheDocument();
  });

  /* « Rattacher Maison, 210 m², Bordeaux
     Caudéran (…) » sortait de l'écran à 390 px (62-450) ; le bouton partagé
     pose `whitespace-nowrap`. Le libellé passe à la ligne. */
  it("le libellé du bouton passe à la ligne plutôt que de sortir de l'écran", () => {
    afficher([{ id: "bien:1", libelle: "Maison, 210 m², Bordeaux Caudéran", montant: 20000 }]);
    const bouton = screen.getByRole("button", { name: /Rattacher Maison/ });
    expect(bouton.className).toMatch(/\bwhitespace-normal\b/);
    expect(bouton.className).not.toMatch(/\bwhitespace-nowrap\b/);
  });

  it("un clic rattache CE bien-là", () => {
    const onRattacher = afficher([
      { id: "bien:0", libelle: "Appart Parisien", montant: 1200000 },
      { id: "bien:1", libelle: "Appart Toulouse", montant: 20000 },
    ]);

    fireEvent.click(
      screen.getByRole("button", { name: /Rattacher Appart Toulouse/ }),
    );

    expect(onRattacher).toHaveBeenCalledWith("bien:1");
  });

  it("plusieurs biens : la phrase se met au pluriel", () => {
    afficher([
      { id: "bien:0", libelle: "Appart Parisien", montant: 1200000 },
      { id: "bien:1", libelle: "Appart Toulouse", montant: 20000 },
    ]);

    expect(screen.getByText(/2 crédits hors bloc, non comptés/)).toBeInTheDocument();
  });

  it("rien à rattacher : aucun bandeau", () => {
    /** Le bandeau ne parle que d'un manque. Sans manque, il n'occupe pas de
     *  place - même règle que le reste de la fiche. */
    afficher([]);

    expect(screen.queryByText(/Rattacher/)).toBeNull();
    expect(screen.queryByText(/hors bloc/)).toBeNull();
  });
});
