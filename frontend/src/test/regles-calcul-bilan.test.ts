/**
 * Règles de calcul du bilan (crédits, précaution, revenus, retraite).
 */
import { describe, expect, it } from "vitest";
import { syntheseCredits, type Credit } from "@/lib/bilan-credits";
import { precautionProposee } from "@/lib/bilan-precaution";
import { synthese, type LigneRevenu, type ParametresBilan } from "@/lib/bilan-revenus";
import { revenusDuFoyerCalcules } from "@/lib/impot-revenu";
import { revenusDuFoyerALaRetraite } from "@/lib/revenus-retraite";

/** Les valeurs par défaut du produit, recopiées du serveur pour les tests seulement. */
const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    pensions_retraites: { abattement_pct: 10, plancher_euros: 454, plafond_euros: 4439 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    cotisations_salariales_pct: 22,
    prelevements_pensions_pct: 9.1,
    prelevements_sociaux_pct: 18.6,
  },
} as unknown as ParametresBilan;

const SALAIRE_BRUT: LigneRevenu = {
  id: "r1", titulaire: "personne1", categorie: "traitements_salaires", libelle: "Salaire", montant_brut: "60000",
};

describe("1. Un net estimé depuis un brut seul ne compte nulle part", () => {
  it("vaut zéro, marqué estimé ; l'imposable estimé garde le brut pour base", () => {
    const s = synthese([SALAIRE_BRUT], P);
    expect([s.details[0].net, s.details[0].netEstime]).toEqual([0, true]);
    expect([s.foyer.net, s.netRecurrent]).toEqual([0, 0]);
    // Gardé : 60 000 x 78 % - 10 %, écran seul (jamais imprimé).
    expect(Math.round(s.details[0].imposable)).toBe(42120);
  });

  it("ses lecteurs disent ce qui manque : endettement, précaution, Revenus du foyer, retraite", () => {
    const s = synthese([SALAIRE_BRUT], P);
    const credits = syntheseCredits(
      [{ id: "c1", type: "auto", titulaire: "personne1", mensualite: "500" } as Credit], P,
      { netRecurrent: s.netRecurrent, netLocatif: s.netLocatif, brutLocatif: s.brutLocatif },
    );
    expect(credits.tauxEndettementPct).toBeNull();
    expect(credits.tauxEndettementBancairePct).toBeNull();
    expect(precautionProposee(s.netRecurrent, 6)).toBeNull();
    expect(revenusDuFoyerCalcules(s.details)).toBe(0);
    expect(revenusDuFoyerALaRetraite({ details: s.details, pensions: ["24000"] })?.ecartPct).toBeNull();
  });

  it("un loyer au seul brut ne compte pas à 70 %", () => {
    const s = synthese([{ id: "r1", titulaire: "foyer", categorie: "fonciers", montant_brut: "10000" }], P);
    expect([s.brutLocatif, s.netLocatif]).toEqual([0, 0]);
  });
});
