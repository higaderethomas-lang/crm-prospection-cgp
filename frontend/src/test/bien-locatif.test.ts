import { describe, expect, it } from "vitest";

import { abattementsMicro, chargesAnnuellesDuBien, rentabiliteBrute, rentabiliteSemiNette, revenuImposableDuBien } from "@/lib/bilan-patrimoine";
import { lignesDerivees } from "@/lib/bilan-revenus";

const n = (s: string) => Number(s) || 0;

describe("la rentabilité locative nette", () => {
  it("au réel : (loyers annuels - charges déductibles) / prix d'achat", () => {
    const r = rentabiliteSemiNette({ prixAchat: "200000", loyerAnnuel: "12000", regimeFiscalLoyers: "reel", chargesDeductibles: "2000" }, n);
    expect(r).toBeCloseTo(5, 5);
  });
  it("lit les loyers mensuels des fiches d'avant, et se tait sans prix", () => {
    expect(rentabiliteSemiNette({ prixAchat: "100000", loyerMensuel: "500", regimeFiscalLoyers: "reel" }, n)).toBeCloseTo(6, 5);
    expect(rentabiliteSemiNette({ loyerAnnuel: "12000", regimeFiscalLoyers: "reel" }, n)).toBeNull();
  });
  it("à l'abattement aussi, la nette lit les charges annuelles du bien ; sans régime aussi", () => {
    const bien = { prixAchat: "200000", loyerAnnuel: "12000", chargesDeductibles: "2000" };
    expect(rentabiliteSemiNette({ ...bien, regimeFiscalLoyers: "micro" }, n)).toBeCloseTo(5, 5);
    expect(rentabiliteSemiNette(bien, n)).toBeCloseTo(5, 5);
    // Sans saisie, le détail ancien ; la taxe foncière du bien se retire aussi.
    const avant = { prixAchat: "200000", loyerAnnuel: "12000", taxeFonciere: "1000", chargesCopropriete: "1000", regimeFiscalLoyers: "micro" };
    expect(rentabiliteSemiNette(avant, n)).toBeCloseTo(5, 5);
  });
  it("900 € de taxe foncière sur 200 000 € retirent 0,45 point", () => {
    const bien = { prixAchat: "200000", loyerAnnuel: "12000", chargesDeductibles: "2000", taxeFonciere: "900" };
    expect(rentabiliteSemiNette(bien, n)).toBeCloseTo(4.55, 5);
  });
});

describe("à l'abattement, les charges du bien ne servent qu'à la rentabilité", () => {
  const AB = abattementsMicro({ revenus: { micro_foncier: { abattement_pct: 30 }, micro_bic_service: { abattement_pct: 50 } } });
  const micro = { type: "Investissement locatif", loyerAnnuel: "10000", regimeFiscalLoyers: "micro" as const, chargesDeductibles: "3000" };
  it("ni dans le revenu imposable (abattement seul) ni dans les charges du foyer", () => {
    expect(revenuImposableDuBien(micro, n, AB)).toBe(7000);
    expect(chargesAnnuellesDuBien(micro, n)).toBe(0);
  });
  it("ni dans les revenus du foyer : la ligne de loyers reste à l'abattement, sans frais réels", () => {
    const [loyer] = lignesDerivees([micro]);
    expect(loyer).toMatchObject({ montant_brut: "10000", abattement: "auto" });
    expect(loyer.frais_reels).toBeUndefined();
  });
  it("au réel, les mêmes charges se déduisent et servent aussi à la rentabilité", () => {
    const reel = { ...micro, regimeFiscalLoyers: "reel" as const };
    expect(revenuImposableDuBien(reel, n, AB)).toBe(7000);
    expect(chargesAnnuellesDuBien(reel, n)).toBe(3000);
    expect(lignesDerivees([reel])[0]).toMatchObject({ abattement: "frais_reels", frais_reels: "3000" });
  });
});

describe("le revenu imposable d'un bien loué", () => {
  const AB = abattementsMicro({ revenus: { micro_foncier: { abattement_pct: 30 }, micro_bic_service: { abattement_pct: 50 } } });
  it("micro-foncier 30 %, micro-BIC 50 %", () => {
    expect(revenuImposableDuBien({ loyerAnnuel: "10000", regimeFiscalLoyers: "micro" }, n, AB)).toBe(7000);
    expect(revenuImposableDuBien({ loyerAnnuel: "10000", regimeLocatif: "bic", regimeFiscalLoyers: "micro" }, n, AB)).toBe(5000);
  });
  it("les abattements suivent les paramètres du bilan, plus de 30 / 50 figés", () => {
    const regles = abattementsMicro({ revenus: { micro_foncier: { abattement_pct: 40 }, micro_bic_service: { abattement_pct: 71 } } });
    expect(revenuImposableDuBien({ loyerAnnuel: "10000", regimeFiscalLoyers: "micro" }, n, regles)).toBe(6000);
    expect(revenuImposableDuBien({ loyerAnnuel: "10000", regimeLocatif: "bic", regimeFiscalLoyers: "micro" }, n, regles)).toBeCloseTo(2900, 6);
  });
  it("réel : loyers moins charges déductibles, jamais négatif", () => {
    expect(revenuImposableDuBien({ loyerAnnuel: "10000", regimeFiscalLoyers: "reel", chargesDeductibles: "3000" }, n, AB)).toBe(7000);
    expect(revenuImposableDuBien({ loyerAnnuel: "1000", regimeFiscalLoyers: "reel", chargesDeductibles: "3000" }, n, AB)).toBe(0);
  });
  it("rien tant que le régime n'est pas choisi", () => {
    expect(revenuImposableDuBien({ loyerAnnuel: "10000" }, n, AB)).toBeNull();
  });
});

describe("rentabilité brute et semi-nette", () => {
  it("brute = loyers annuels / prix d'achat, sans aucune charge", () => {
    const bien = { prixAchat: "200000", loyerAnnuel: "12000", taxeFonciere: "1000", chargesCopropriete: "1000" };
    expect(rentabiliteBrute(bien, n)).toBeCloseTo(6, 5);
  });

  /* La taxe foncière du bien se retire aussi de la
     semi-nette, même partie sur la ligne du foyer (la rentabilité gagnait TF / prix). */
  it("semi-nette au réel sans saisie = (loyers - copropriété, gestion, assurance d'avant - taxe foncière) / prix", () => {
    const bien = {
      prixAchat: "200000", loyerAnnuel: "12000", regimeFiscalLoyers: "reel", taxeFonciere: "1000", chargesCopropriete: "500",
      fraisGestion: "300", autresChargesBien: "200",
    };
    expect(rentabiliteSemiNette(bien, n)).toBeCloseTo(5, 5);
  });

  it("le prix d'achat exclut frais de notaire et travaux : seul le prix compte", () => {
    expect(rentabiliteBrute({ prixAchat: "100000", loyerMensuel: "500" }, n)).toBeCloseTo(6, 5);
  });

  it("sans prix d'achat ni loyer : rien, on n'invente pas", () => {
    expect(rentabiliteBrute({ loyerAnnuel: "12000" }, n)).toBeNull();
    expect(rentabiliteBrute({ prixAchat: "100000" }, n)).toBeNull();
  });
});
