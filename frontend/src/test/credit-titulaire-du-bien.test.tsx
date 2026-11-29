/**
 * Rattacher un bien à un crédit REPREND son attribution.
 *
 * Le titulaire d'un crédit rattaché à un bien d'un seul membre ne naît
 * pas « Les deux ». La fiche traduit
 * l'attribution du bien en position (`titulaire` sur la ligne de bien
 * qu'elle passe au bloc) ; la fenêtre du crédit l'applique au choix du bien,
 * et l'écrit en UNE fois à l'enregistrement. La répartition reste
 * modifiable après coup.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { BlocCredits } from "@/components/crm/BlocCredits";
import type { Credit } from "@/lib/bilan-credits";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

const REFERENTIEL = {
  parametres: {
    endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  },
  credits: {
    types: [
      { code: "immo_rp", libelle: "Immobilier - résidence principale", immobilier: true },
    ],
    natures: [{ code: "amortissable", libelle: "Amortissable" }],
    garanties: [{ code: "aucune", libelle: "Aucune" }],
  },
} as unknown as ReferentielBilan;

const CREDIT: Credit = {
  id: "c1", type: "immo_rp", libelle: "Résidence principale", preteur: "Banque Exemple",
  titulaire: "foyer", bien_id: null, nature: "amortissable", periodicite: "mensuelle",
  capital_initial: "200 000", taux_nominal_pct: "3", duree_mois: "240",
  date_deblocage: "2021-01-01",
};

function afficher(
  biens: { id: string; libelle: string; titulaire?: "personne1" | "personne2" | "foyer" }[],
  onChange = vi.fn(),
) {
  render(
    <BlocCredits
      credits={[CREDIT]}
      biens={biens}
      personnes={[
        { cle: "personne1", libelle: "Bernard" },
        { cle: "personne2", libelle: "Wilfrid" },
      ]}
      referentiel={REFERENTIEL}
      revenus={{ netRecurrent: 60000, netLocatif: 0 }}
      onChange={onChange}
    />,
  );
  return onChange;
}

async function choisirLeBien() {
  fireEvent.click(
    await screen.findByRole("button", { name: "Ouvrir le détail : Prêt résidence principale" }),
  );
  const fenetre = await screen.findByRole("dialog");
  fireEvent.click(within(fenetre).getByRole("combobox", { name: "Bien rattaché" }));
  fireEvent.click(await screen.findByRole("option", { name: "Appart Toulouse" }));
  fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
}

describe("Le titulaire d'un crédit rattaché à un bien", () => {
  it("reprend l'attribution du bien, en une seule écriture", async () => {
    const onChange = afficher([
      { id: "bien:0", libelle: "Appart Toulouse", titulaire: "personne1" },
    ]);
    await choisirLeBien();
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith([
      { ...CREDIT, bien_id: "bien:0", titulaire: "personne1" },
    ]);
  });

  it("garde la répartition saisie quand l'attribution du bien n'est pas tranchée", async () => {
    const onChange = afficher([{ id: "bien:0", libelle: "Appart Toulouse" }]);
    await choisirLeBien();
    expect(onChange).toHaveBeenCalledWith([{ ...CREDIT, bien_id: "bien:0" }]);
  });
});
