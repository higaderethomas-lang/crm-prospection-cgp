import { describe, expect, it } from "vitest";

import { capitalEmpruntable } from "@/lib/credit-inverse";
import { detailCredit, mensualiteEtCrdCalculables, type Credit } from "@/lib/bilan-credits";

const base = (extra: Partial<Credit>): Credit => ({
  id: "c1", type: "immo_rp", titulaire: "foyer", nature: "amortissable", periodicite: "mensuelle", ...extra,
});
const AU = new Date(2026, 10, 8);

/* Aucun champ ne
   se déduit plus des autres. Mêmes cas au serveur
   (`test_bilan_credits.py`). */
describe("un champ vide reste vide", () => {
  it("le taux ne se déduit plus d'une mensualité saisie : ni taux, ni capital restant dû", () => {
    const credit = base({ capital_initial: "200000", mensualite: "1109.20", duree_mois: "240", date_deblocage: "2016-11-08" });
    expect(mensualiteEtCrdCalculables(credit)).toBe(false);
    const detail = detailCredit(credit, undefined, AU);
    expect(detail.capitalRestantDuCalcule).toBeNull();
    expect(detail.capitalRestantDu).toBe(0);
    expect(detail.mensualite).toBe(1109.2);
    expect(detail.champsManquants).toContain("taux_nominal_pct");
  });

  /* Le capital restant dû d'un
     in fine ou d'un relais est le capital emprunté saisi jusqu'au terme (inconnu :
     encore dû) ; sans taux, aucune mensualité ne se calcule. */
  it.each(["in_fine", "relais"] as const)("un %s sans taux doit son capital emprunté, sans mensualité calculée", (nature) => {
    const detail = detailCredit(base({ nature, capital_initial: "150000" }), undefined, AU);
    expect([detail.capitalRestantDu, detail.capitalRestantDuCalcule, detail.mensualite]).toEqual([150000, 150000, 0]);
  });

  it("terme passé (2005 + 180 mois), plus rien dû", () => {
    const detail = detailCredit(base({ nature: "in_fine", capital_initial: "150000", duree_mois: "180", date_deblocage: "2005-01-01" }), undefined, AU);
    expect([detail.capitalRestantDu, detail.termine]).toEqual([0, true]);
  });

  it("taux, durée et capital restant dû ne datent plus le début : ni fin, ni durée restante", () => {
    const credit = base({
      capital_initial: "1000000", taux_nominal_pct: "2", duree_mois: "240",
      capital_restant_du: "709962", date_valorisation: "2026-11-15",
    });
    const detail = detailCredit(credit, undefined, new Date(2026, 10, 15));
    expect(detail.dateFin).toBeNull();
    expect(detail.capitalRestantDu).toBe(709962);
    expect(detail.champsManquants).toContain("date_deblocage");
  });

  it("le capital emprunté ne se déduit plus de la mensualité, du taux et de la durée", () => {
    const detail = detailCredit(base({ mensualite: "1109.20", taux_nominal_pct: "3", duree_mois: "240" }), undefined, AU);
    expect(detail.champsManquants).toContain("capital_initial");
    expect(detail.capitalRestantDuCalcule).toBeNull();
  });
});

describe("la capacité d'emprunt projetée", () => {
  it("1 000 €/mois à 3,5 % sur 20 ans permet environ 172 400 €", () => {
    expect(capitalEmpruntable(1000, 3.5, 20)).toBeCloseTo(172400, -2);
  });
  it("plus long, plus de capital ; rien sans mensualité disponible", () => {
    expect(capitalEmpruntable(1000, 4, 25)).toBeGreaterThan(capitalEmpruntable(1000, 3.5, 20));
    expect(capitalEmpruntable(-50, 3.5, 20)).toBe(0);
  });
});
