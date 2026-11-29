/**
 * Changer la catégorie d'un revenu après avoir saisi son net ne doit pas
 * poser le régime par défaut sur l'ancien brut, resté vide. Sinon un BNC net
 * de 150 000 € (au-dessus du seuil de 77 700 €) partirait en micro-BNC, avec
 * l'abattement de 34 % à tort.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { BlocRevenus } from "@/components/crm/BlocRevenus";
import type { LigneRevenu, ReferentielBilan } from "@/lib/bilan-revenus";

const REFERENTIEL = {
  revenus: { categories: [], titulaires: ["personne1", "personne2", "foyer"], periodicites: [] },
  parametres: {
    millesime: 2026,
    precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
    endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
    retraite: {},
    revenus: {
      traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
      micro_bnc: { abattement_pct: 34, plancher_euros: 305 },
    },
  },
  hypotheses: [],
} as unknown as ReferentielBilan;

/* Roster fictif fermé : Wilfrid Bouvier. */
const PERSONNES = [{ cle: "personne1" as const, libelle: "Wilfrid BOUVIER" }];

/* La catégorie se change dans la fenêtre du revenu. */
function changerCategorie(ligne: LigneRevenu, libelle: string) {
  const onChange = vi.fn();
  render(<BlocRevenus lignes={[ligne]} biens={[]} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={onChange} />);
  fireEvent.click(screen.getByRole("button", { name: /^Ouvrir le détail : / }));
  const fenetre = screen.getByRole("dialog");
  fireEvent.keyDown(within(fenetre).getByLabelText("Catégorie de revenu"), { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: libelle }));
  const bouton = within(fenetre).getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
  if (bouton.disabled) return null;
  fireEvent.click(bouton);
  return onChange.mock.calls.at(-1)![0][0] as LigneRevenu;
}

describe("le régime par défaut se calcule sur le net saisi", () => {
  const ligne: LigneRevenu = {
    id: "l1", titulaire: "personne1", categorie: "traitements_salaires", abattement: "auto",
    montant_brut: "", montant_net: "150 000",
  };

  it("un BNC net de 150 000 € passe au réel", () => {
    expect(changerCategorie(ligne, "BNC")).toMatchObject({ categorie: "bnc", regime: "reel" });
  });

  it("un BNC net de 50 000 € reste au micro", () => {
    expect(changerCategorie({ ...ligne, montant_net: "50 000" }, "BNC"))
      .toMatchObject({ categorie: "bnc", regime: "micro_bnc" });
  });

  /* Un brut seul ne compte pas, la
     fenêtre n'enregistre pas sans le net (qui recalcule le régime sur lui). */
  it("une ligne d'avant qui n'a que son brut ne s'enregistre pas sans son net", () => {
    expect(changerCategorie({ ...ligne, montant_net: "", montant_brut: "150 000" }, "BNC")).toBeNull();
  });

  /* Les seuils micro se lisent sur les recettes. Une ligne d'avant
     qui porte les deux (brut 90 000, net 60 000) se lit sur son brut, comme
     la base de l'abattement micro (`baseDeDepart`). */
  it("une ligne d'avant qui porte brut et net se lit sur le brut", () => {
    expect(changerCategorie({ ...ligne, montant_net: "60 000", montant_brut: "90 000" }, "BNC"))
      .toMatchObject({ categorie: "bnc", regime: "reel" });
  });
});
