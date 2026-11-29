import { describe, expect, it } from "vitest";
import { rendementAnnualise, rendementConnu, rendementDeLaLigne, saisieRendementComplete } from "@/lib/rendement-support";

const jour = new Date(Date.UTC(2026, 10, 9));
const base = { totalVersements: 10_000, valeur: 12_100, versementMensuel: 0, dateOuverture: "09/11/2024", aujourdhui: jour };

/** Rejoue un TRI : chaque flux capitalisé jusqu'au jour, au taux annuel `r` (%). */
function rejouer(r: number, flux: { date: Date; montant: number }[], au: Date) {
  return flux.reduce(
    (total, f) => total + f.montant * (1 + r / 100) ** ((au.getTime() - f.date.getTime()) / (365.25 * 86_400_000)),
    0,
  );
}

describe("rendementAnnualise", () => {
  it("un versement unique : 10 000 devenus 12 100 en deux ans, soit 10 % par an", () => {
    expect(rendementAnnualise(base)).toBeCloseTo(10, 0);
  });

  it("lit une date ISO comme une date française", () => {
    expect(rendementAnnualise({ ...base, dateOuverture: "2024-11-09" })).toBeCloseTo(10, 0);
  });

  it("une moins-value donne un rendement négatif", () => {
    expect(rendementAnnualise({ ...base, valeur: 9_000 })!).toBeLessThan(0);
  });

  it("ne propose rien sans les éléments, ni sous trois mois d'ancienneté", () => {
    expect(rendementAnnualise({ ...base, totalVersements: 0 })).toBeUndefined();
    expect(rendementAnnualise({ ...base, valeur: 0 })).toBeUndefined();
    expect(rendementAnnualise({ ...base, dateOuverture: "" })).toBeUndefined();
    expect(rendementAnnualise({ ...base, dateOuverture: "31/02/2024" })).toBeUndefined();
    expect(rendementAnnualise({ ...base, dateOuverture: "09/10/2026" })).toBeUndefined();
  });
});

describe("un taux de rendement interne (TRI)", () => {
  it("cas de contrôle : 50 000 devenus 58 000 en 6 ans, sans versement, font 2,5 % par an", () => {
    expect(rendementAnnualise({
      totalVersements: 50_000, valeur: 58_000, versementMensuel: 0,
      dateOuverture: "09/11/2020", aujourdhui: jour,
    })).toBe(2.5);
  });

  it("des versements réguliers font BAISSER le rendement : plus de capital pour la même valorisation", () => {
    const sans = rendementAnnualise({ ...base, totalVersements: 50_000, valeur: 58_000, dateOuverture: "09/11/2020" })!;
    const avec = rendementAnnualise({
      ...base, totalVersements: 50_000, valeur: 58_000, dateOuverture: "09/11/2020", versementMensuel: 50,
    })!;
    expect(avec).toBeLessThan(sans);
  });

  it("le versement initial à l'ouverture, chaque mensualité à sa date : le TRI rejoue la valorisation", () => {
    // 10 000 le 2024-11-09, puis 200 le 9 de chaque mois jusqu'au 2026-11-09 inclus (24 versements).
    const e = { totalVersements: 10_000, valeur: 16_000, versementMensuel: 200, dateOuverture: "09/11/2024", aujourdhui: jour };
    const r = rendementAnnualise(e)!;
    const flux = [
      { date: new Date(Date.UTC(2024, 10, 9)), montant: 10_000 },
      ...Array.from({ length: 24 }, (_, k) => ({ date: new Date(Date.UTC(2024, 10 + k + 1, 9)), montant: 200 })),
    ];
    const rejoue = rejouer(r, flux, jour);
    expect(rejoue).toBeGreaterThan(16_000 * 0.999);
    expect(rejoue).toBeLessThan(16_000 * 1.001);
    // 14 800 engagés pour 16 000 : bien moins que les 26 % qu'afficherait 10 000 -> 16 000 seul.
    expect(r).toBeGreaterThan(0);
    expect(r).toBeLessThan(rendementAnnualise({ ...e, versementMensuel: 0 })!);
  });

  it("une mensualité posée un 31 tombe le dernier jour des mois courts, sans planter", () => {
    const r = rendementAnnualise({
      totalVersements: 1_000, valeur: 3_000, versementMensuel: 100, dateOuverture: "31/01/2025", aujourdhui: jour,
    });
    expect(r === undefined || Number.isFinite(r)).toBe(true);
  });
});

describe("une fiche d'avant sans date d'ouverture", () => {
  it("ne plante pas : pas de date, pas de proposition", () => {
    expect(rendementAnnualise({ ...base, dateOuverture: undefined as unknown as string })).toBeUndefined();
  });
});

describe("un contrat alimenté seulement au mois", () => {
  it("donne un rendement sans versement initial (200 €/mois pendant 3 ans, 8 000 € à date)", () => {
    const r = rendementAnnualise({
      totalVersements: 0, versementMensuel: 200, valeur: 8000,
      dateOuverture: "11/11/2023", aujourdhui: new Date(Date.UTC(2026, 10, 11)),
    });
    // 36 versements de 200 € (7 200 €) devenus 8 000 € : environ 7 % par an.
    expect(r).toBeGreaterThan(6.5);
    expect(r).toBeLessThan(8);
  });
});

describe("les versements complémentaires, chacun à sa date", () => {
  it("un versement ponctuel compte : sans lui, le rendement serait trop élevé", () => {
    const sans = rendementAnnualise({ ...base, valeur: 17_600 })!;
    const avec = rendementAnnualise({
      ...base, valeur: 17_600, versementsComplementaires: [{ montant: 5_000, date: "09/11/2025" }],
    })!;
    expect(avec).toBeLessThan(sans);
    const r = avec;
    const flux = [
      { date: new Date(Date.UTC(2024, 10, 9)), montant: 10_000 },
      { date: new Date(Date.UTC(2025, 10, 9)), montant: 5_000 },
    ];
    expect(rejouer(r, flux, jour)).toBeCloseTo(17_600, -2);
  });

  it("plusieurs lignes, dates ISO acceptées", () => {
    const r = rendementAnnualise({
      ...base, valeur: 20_000,
      versementsComplementaires: [{ montant: 3_000, date: "2025-05-09" }, { montant: 2_000, date: "09/02/2026" }],
    })!;
    const flux = [
      { date: new Date(Date.UTC(2024, 10, 9)), montant: 10_000 },
      { date: new Date(Date.UTC(2025, 4, 9)), montant: 3_000 },
      { date: new Date(Date.UTC(2026, 1, 9)), montant: 2_000 },
    ];
    expect(rejouer(r, flux, jour)).toBeCloseTo(20_000, -2);
  });

  it("ignore une ligne incomplète, future, ou sans montant", () => {
    const seul = rendementAnnualise(base);
    expect(rendementAnnualise({
      ...base,
      versementsComplementaires: [
        { montant: 1_000, date: "" }, { montant: 0, date: "09/01/2025" }, { montant: 1_000, date: "09/01/2027" },
      ],
    })).toBe(seul);
  });

  it("un versement antérieur à l'ouverture se pose à l'ouverture", () => {
    const r = rendementAnnualise({
      ...base, totalVersements: 5_000, versementsComplementaires: [{ montant: 5_000, date: "01/01/2020" }],
    });
    expect(r).toBe(rendementAnnualise(base));
  });

  it("sans versement initial, les complémentaires suffisent", () => {
    expect(rendementAnnualise({
      ...base, totalVersements: 0, versementsComplementaires: [{ montant: 10_000, date: "09/11/2024" }],
    })).toBe(rendementAnnualise(base));
  });
});

describe("le rendement connu d'une ligne (constat « placement peu rentable »)", () => {
  const n = (m: string) => Number(m.replace(/\s/g, "").replace(",", ".")) || 0;
  const jour = new Date(Date.UTC(2026, 10, 11));
  it("la saisie du CGP prime, virgule et signe % compris", () => {
    expect(rendementConnu({ encours: "58000", rendement: "2,5 %", totalVersements: "1", dateOuverture: "2020-11-11" }, n, jour)).toBe(2.5);
  });
  it("sans saisie, le rendement calculé ; sans données, rien", () => {
    expect(rendementConnu({ encours: "58000", totalVersements: "50000", dateOuverture: "2020-11-11", versementsReguliers: "non" }, n, jour)).toBeCloseTo(2.5, 1);
    // Programmés sans réponse : la saisie n'est pas complète, rien.
    expect(rendementConnu({ encours: "58000", totalVersements: "50000", dateOuverture: "2020-11-11" }, n, jour)).toBeNull();
    expect(rendementConnu({ encours: "58000" }, n, jour)).toBeNull();
  });
});

/* Le rendement indicatif ne se calcule qu'une
   fois la saisie complète : date d'ouverture, versement initial, versements
   programmés renseignés ou case décochée, valorisation à date. Tant que c'est
   incomplet : rien, pas de valeur provisoire. */
describe("la saisie complète d'un support", () => {
  const n = (m: string) => Number(m.replace(/\s/g, "").replace(",", ".")) || 0;
  const au = new Date(Date.UTC(2026, 10, 24));
  const complete = {
    encours: "14000", dateOuverture: "24/11/2024", totalVersements: "10000",
    versementsReguliers: "oui" as const, versementMensuel: "100",
  };

  it("complète : date, versement initial, programmés renseignés, valorisation", () => {
    expect(saisieRendementComplete(complete, n)).toBe(true);
    // « Non » répondu : pas de programmés à attendre.
    expect(saisieRendementComplete({ ...complete, versementsReguliers: "non", versementMensuel: "" }, n)).toBe(true);
  });

  it("question des programmés sans réponse : rien (PER à 80,6 %)", () => {
    expect(saisieRendementComplete({ ...complete, versementsReguliers: "", versementMensuel: "" }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, versementsReguliers: undefined, versementMensuel: undefined }, n)).toBe(false);
    // Une ligne d'avant les boutons Oui / Non qui porte un montant mensuel vaut « Oui ».
    expect(saisieRendementComplete({ ...complete, versementsReguliers: undefined }, n)).toBe(true);
  });

  it("incomplète sans date d'ouverture lisible (frappe en cours comprise)", () => {
    expect(saisieRendementComplete({ ...complete, dateOuverture: "" }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, dateOuverture: "24/11/20" }, n)).toBe(false);
  });

  it("incomplète sans versement initial ; « 0 » est une saisie (contrat alimenté au mois)", () => {
    expect(saisieRendementComplete({ ...complete, totalVersements: "" }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, totalVersements: undefined }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, totalVersements: "0" }, n)).toBe(true);
  });

  it("incomplète case cochée sans montant mensuel (le PER à 80,6 % avant les mensuels)", () => {
    expect(saisieRendementComplete({ ...complete, versementMensuel: "" }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, versementMensuel: "0" }, n)).toBe(false);
  });

  it("incomplète sans valorisation à date", () => {
    expect(saisieRendementComplete({ ...complete, encours: "" }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, encours: "0" }, n)).toBe(false);
  });

  it("un versement complémentaire à moitié saisi rend la saisie incomplète ; une ligne vide ne compte pas", () => {
    expect(saisieRendementComplete({ ...complete, versementsComplementaires: [{ montant: "", date: "" }] }, n)).toBe(true);
    expect(saisieRendementComplete({ ...complete, versementsComplementaires: [{ montant: "5000", date: "" }] }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, versementsComplementaires: [{ montant: "", date: "15/06/2025" }] }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, versementsComplementaires: [{ montant: "5000", date: "15/06/20" }] }, n)).toBe(false);
    expect(saisieRendementComplete({ ...complete, versementsComplementaires: [{ montant: "5000", date: "15/06/2025" }] }, n)).toBe(true);
  });

  it("rendementDeLaLigne ne propose rien tant que la saisie est incomplète", () => {
    expect(rendementDeLaLigne({ ...complete, versementMensuel: "" }, n, au)).toBeUndefined();
    expect(rendementDeLaLigne({ ...complete, totalVersements: "" }, n, au)).toBeUndefined();
    expect(rendementConnu({ ...complete, totalVersements: "" }, n, au)).toBeNull();
  });

  /* Cas chiffrés, rejoués à part (TRI daté, années = jours / 365,25). */
  it("10 000 € à l'ouverture + 100 €/mois pendant 2 ans, 14 000 € à date : 7 % par an", () => {
    expect(rendementDeLaLigne(complete, n, au)).toBe(7);
  });

  it("5 000 € devenus 20 000 € en 3 ans, sans programmés : 58,7 % (racine cubique de 4, moins 1)", () => {
    const per = { encours: "20000", dateOuverture: "24/11/2023", totalVersements: "5000", versementsReguliers: "non" };
    expect(rendementDeLaLigne(per, n, au)).toBe(58.7);
    // Les 300 €/mois saisis ramènent le même PER à 12,5 %.
    expect(rendementDeLaLigne({ ...per, versementsReguliers: "oui", versementMensuel: "300" }, n, au)).toBe(12.5);
  });

  it("programmés et complémentaires ensemble : 20 000 € + 200 €/mois sur 5 ans + 5 000 € le 15/06/2024, 45 000 € à date : 5,2 %", () => {
    expect(rendementDeLaLigne({
      encours: "45000", dateOuverture: "24/11/2021", totalVersements: "20000",
      versementsReguliers: "oui", versementMensuel: "200",
      versementsComplementaires: [{ montant: "5000", date: "15/06/2024" }],
    }, n, au)).toBe(5.2);
  });

  it("contrat alimenté seulement au mois : versement initial à 0", () => {
    const r = rendementDeLaLigne({
      encours: "8000", dateOuverture: "11/11/2023", totalVersements: "0", versementsReguliers: "oui", versementMensuel: "200",
    }, n, new Date(Date.UTC(2026, 10, 11)));
    expect(r).toBeGreaterThan(6.5);
    expect(r).toBeLessThan(8);
  });
});
