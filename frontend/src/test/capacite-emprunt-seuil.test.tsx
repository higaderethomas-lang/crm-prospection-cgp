/**
 * Au-delà du seuil d'endettement, pas de cases
 * « Mensualité disponible » ni « Empruntable sur 20 / 25 ans » à 0 € ; une
 * seule ligne « Endettement au-delà de 35 % : pas de capacité d'emprunt à
 * date », mention « Indicatif ». Le taux actuel reste affiché.
 *
 * Le foyer de démo (`charges-annuelles-foyer.test.ts`) : 2 600 €/mois de crédit et
 * 2 400 €/an de pension versée sur (86 800 - 8 000 + 70 % x 12 000) / 12 =
 * 7 266,67 €/mois de revenus bancaires : 2 800 / 7 266,67 = 38,5 %.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";

import { BlocCredits } from "@/components/crm/BlocCredits";
import type { Credit } from "@/lib/bilan-credits";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

const REFERENTIEL = {
  parametres: {
    endettement: {
      seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5,
      taux_reference_20_ans_pct: 3.5, taux_reference_25_ans_pct: 4,
    },
  },
  credits: { types: [{ code: "immo_locatif", libelle: "Immobilier - locatif", immobilier: true }], natures: [], garanties: [] },
} as unknown as ReferentielBilan;

const CREDIT: Credit = {
  id: "c1", type: "immo_locatif", libelle: "Prêt T2 Tours", titulaire: "personne1",
  mensualite: "2600", capital_restant_du: "150000",
};

const monter = (revenus: { netRecurrent: number; netLocatif: number; brutLocatif?: number; pensionsVersees?: number }) => render(
  <BlocCredits
    credits={[CREDIT]} biens={[]} personnes={[{ cle: "personne1", libelle: "Karen" }]}
    referentiel={REFERENTIEL} revenus={revenus} onChange={vi.fn()}
  />,
);
const sansEspaces = (texte: string | null | undefined) => (texte ?? "").replace(/\s/g, " ");

describe("au-delà de 35 % d'endettement, une seule ligne", () => {
  it("foyer de démo à 38,5 % : le taux reste, les trois cases à 0 € partent", () => {
    monter({ netRecurrent: 86800, netLocatif: 8000, brutLocatif: 12000, pensionsVersees: 2400 });
    const bloc = screen.getByTestId("synthese-emprunt");
    expect(sansEspaces(within(bloc).getByText("Taux d'endettement actuel").nextElementSibling?.textContent)).toBe("38,5 %");
    expect(within(bloc).getByText("Endettement au-delà de 35 % : pas de capacité d'emprunt à date")).toBeInTheDocument();
    expect(within(bloc).queryByText(/Mensualité disponible/)).toBeNull();
    expect(within(bloc).queryByText(/Empruntable sur/)).toBeNull();
    // « Indicatif » une fois, pas répété sur la ligne.
    expect(within(bloc).getAllByText(/Indicatif/)).toHaveLength(1);
  });

  it("sous le seuil, les quatre cases restent, la mensualité dit son unité", () => {
    monter({ netRecurrent: 120000, netLocatif: 0 });
    const bloc = screen.getByTestId("synthese-emprunt");
    expect(within(bloc).queryByText(/Endettement au-delà/)).toBeNull();
    // 35 % de 10 000 €/mois moins 2 600 : 900 €/mois.
    expect(sansEspaces(within(bloc).getByText(/Mensualité disponible/).nextElementSibling?.textContent)).toBe("900 €/mois");
    expect(within(bloc).getAllByText(/Empruntable sur/)).toHaveLength(2);
  });
});
