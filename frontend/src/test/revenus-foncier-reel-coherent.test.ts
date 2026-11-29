/**
 * Un bien loué au réel, 15 000 € de loyers et
 * 8 000 € de charges déductibles, rend 7 000 € de revenu net partout. Le
 * constat d'avant : 7 000 € sur le bien, 79 420 € « net » en tête de Revenus
 * (loyers × (1 - 17,2 %), charges ignorées) et 82 000 € de revenus du foyer
 * dans Fiscalité (loyers bruts). « Revenus du foyer » est la somme de
 * la colonne de Revenus, le même total que son en-tête.
 *
 * Puis le bien remonte dans Revenus à son loyer BRUT (15 000), partout à la fois (colonne,
 * en-tête, revenus du foyer) ; les 8 000 € de charges ne jouent que sur
 * l'imposable (7 000), comme sur le bien.
 */
import { describe, expect, it } from "vitest";

import { lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan } from "@/lib/bilan-revenus";
import { revenuImposableDuBien } from "@/lib/bilan-patrimoine";
import { revenusDuFoyerCalcules } from "@/lib/impot-revenu";
import { montantEnNombre } from "@/lib/formats";

const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    prelevements_sociaux_derogatoires_pct: 17.2,
  },
};

const SALAIRE: LigneRevenu = { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "67000" };
const T2_REEL = { description: "T2", loyerAnnuel: "15000", regimeFiscalLoyers: "reel" as const, chargesDeductibles: "8000", attribution: "personne1" };

describe("le revenu d'un bien au réel, le même partout", () => {
  it("15 000 € de loyers dans la colonne, en tête de Revenus et dans les revenus du foyer ; 7 000 € imposables, comme sur le bien", () => {
    const s = synthese(lignesDuBilan([SALAIRE], [T2_REEL]), P);
    const loyer = s.details.find((d) => d.ligne.origine === "bien_locatif")!;
    expect(revenuImposableDuBien(T2_REEL, montantEnNombre, { foncier: 30, bic: 50 })).toBe(7000);
    expect(loyer.net).toBe(15000);
    expect(loyer.imposable).toBe(7000);
    // Les loyers du bien, pas un taux de passage.
    expect(loyer.netEstime).toBe(false);
    expect(s.foyer.net).toBe(82000);
    expect(revenusDuFoyerCalcules(s.details)).toBe(82000);
  });

  it("au micro-foncier, le net avant abattement est le loyer ; l'abattement ne joue que sur l'imposable", () => {
    const s = synthese(lignesDuBilan([], [{ ...T2_REEL, regimeFiscalLoyers: "micro" as const }]), P);
    expect(s.details[0].net).toBe(15000);
    expect(s.details[0].imposable).toBe(10500);
    expect(revenusDuFoyerCalcules(s.details)).toBe(15000);
  });

  it("les revenus du foyer sont le total de la colonne de Revenus, allocations comprises", () => {
    const allocation: LigneRevenu = { id: "a", titulaire: "foyer", categorie: "prestations_sociales", montant_net: "3000" };
    const s = synthese(lignesDuBilan([SALAIRE, allocation], []), P);
    expect(revenusDuFoyerCalcules(s.details)).toBe(s.foyer.net);
    expect(s.foyer.net).toBe(70000);
  });
});
