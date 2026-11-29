/**
 * Le lien « N crédits rattachés » d'un bien mène au crédit précis (actif et
 * crédit restent liés) : il arrive désigné, et visible, au lieu de laisser
 * chercher dans l'onglet Charges. Un crédit se saisit dans une fenêtre : la ligne
 * désignée est mise en avant, la fenêtre ne s'ouvre pas d'elle-même.
 */
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BlocCredits } from "@/components/crm/BlocCredits";
import type { Credit } from "@/lib/bilan-credits";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

const REFERENTIEL = {
  parametres: { endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 } },
  credits: {
    types: [{ code: "immo_rp", libelle: "Immobilier - résidence principale", immobilier: true }],
    natures: [{ code: "amortissable", libelle: "Amortissable" }],
    garanties: [{ code: "aucune", libelle: "Aucune" }],
  },
} as unknown as ReferentielBilan;

const credit = (id: string, libelle: string): Credit => ({
  id, type: "consommation", libelle, titulaire: "foyer", bien_id: null, nature: "amortissable",
  periodicite: "mensuelle", capital_initial: "200 000", taux_nominal_pct: "3", duree_mois: "240",
  date_deblocage: "2021-01-01",
});

function afficher(creditsAOuvrir?: string[]) {
  render(
    <BlocCredits
      credits={[credit("c1", "Prêt A"), credit("c2", "Prêt B"), credit("c3", "Prêt C")]}
      biens={[{ id: "bien:0", libelle: "Appartement" }]}
      personnes={[{ cle: "personne1", libelle: "Bernard" }]}
      referentiel={REFERENTIEL}
      revenus={{ netRecurrent: 60000, netLocatif: 0 }}
      onChange={vi.fn()}
      creditsAOuvrir={creditsAOuvrir}
    />,
  );
}

afterEach(() => vi.restoreAllMocks());

const ligne = (libelle: string) =>
  screen.getByRole("button", { name: `Ouvrir le détail : ${libelle}` }).closest("[id^=credit-]") as HTMLElement;

describe("le crédit désigné par le lien arrive mis en avant", () => {
  it("désigne le crédit demandé, pas les autres", async () => {
    afficher(["c2"]);
    await screen.findByRole("button", { name: "Ouvrir le détail : Prêt B" });
    expect(ligne("Prêt B")).toHaveAttribute("data-designe", "true");
    expect(ligne("Prêt A")).not.toHaveAttribute("data-designe");
    expect(ligne("Prêt C")).not.toHaveAttribute("data-designe");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("désigne tous les crédits d'un bien qui en porte plusieurs", async () => {
    afficher(["c1", "c3"]);
    await screen.findByRole("button", { name: "Ouvrir le détail : Prêt A" });
    expect(ligne("Prêt A")).toHaveAttribute("data-designe", "true");
    expect(ligne("Prêt C")).toHaveAttribute("data-designe", "true");
    expect(ligne("Prêt B")).not.toHaveAttribute("data-designe");
  });

  it("amène le crédit à l'écran", async () => {
    const defiler = vi.spyOn(Element.prototype, "scrollIntoView");
    afficher(["c2"]);
    await screen.findByRole("button", { name: "Ouvrir le détail : Prêt B" });
    expect(defiler).toHaveBeenCalled();
    const cible = defiler.mock.instances[0] as unknown as HTMLElement;
    expect(cible.id).toBe("credit-c2");
  });

  it("sans demande, rien n'est désigné et rien ne défile", async () => {
    const defiler = vi.spyOn(Element.prototype, "scrollIntoView");
    afficher(undefined);
    await screen.findByRole("button", { name: "Ouvrir le détail : Prêt A" });
    expect(ligne("Prêt A")).not.toHaveAttribute("data-designe");
    expect(defiler).not.toHaveBeenCalled();
  });

  it("un crédit qui n'existe plus ne casse rien", async () => {
    afficher(["disparu"]);
    expect(await screen.findByRole("button", { name: "Ouvrir le détail : Prêt A" })).toBeInTheDocument();
  });
});
