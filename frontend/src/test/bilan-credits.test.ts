/**
 * Les crédits côté écran (bloc 9.1).
 *
 * Le corpus `tools/cas_reference_bilan.json` est lu ici ET par
 * `backend/tests/test_bilan_credits.py` : les formules d'amortissement
 * doivent donner le même chiffre des deux côtés, sinon la mensualité
 * affichée pendant la saisie ne serait pas celle du document.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  capitalRestantDu, champsManquants, detailCredit, mensualiteAmortissable,
  passifDuBilan, syntheseCredits, tauxDePeriode, type Credit,
} from "@/lib/bilan-credits";
import type { ParametresBilan } from "@/lib/bilan-revenus";

const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {}, revenus: {},
} as unknown as ParametresBilan;

const AU = new Date("2026-01-01");
const CORPUS = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
).credits as {
  mensualites: { nom: string; capital: number; taux_annuel_pct: number; echeances: number; mensualite: number }[];
  capital_restant_du: { nom: string; capital: number; taux_annuel_pct: number; echeances: number; payees: number; crd: number }[];
};

describe("Les formules, mêmes cas qu'au serveur", () => {
  it.each(CORPUS.mensualites.map((c) => [c.nom, c] as const))("mensualité : %s", (_n, cas) => {
    const taux = tauxDePeriode(cas.taux_annuel_pct, "mensuelle");
    expect(Math.round(mensualiteAmortissable(cas.capital, taux, cas.echeances) * 100) / 100)
      .toBe(cas.mensualite);
  });

  it.each(CORPUS.capital_restant_du.map((c) => [c.nom, c] as const))("CRD : %s", (_n, cas) => {
    const taux = tauxDePeriode(cas.taux_annuel_pct, "mensuelle");
    expect(Math.round(capitalRestantDu(cas.capital, taux, cas.echeances, cas.payees) * 100) / 100)
      .toBe(cas.crd);
  });
});

const CREDIT: Credit = {
  id: "c1", type: "immo_rp", libelle: "Résidence principale", titulaire: "foyer",
  bien_id: "b1", nature: "amortissable", periodicite: "mensuelle",
  capital_initial: "200 000", taux_nominal_pct: "3", duree_mois: "240",
  date_deblocage: "2021-01-01",
};

describe("Le CGP saisit ce qu'il a, l'outil calcule le reste", () => {
  it("la mensualité et le capital restant dû se déduisent", () => {
    const detail = detailCredit(CREDIT, P, AU);
    expect(Math.round(detail.mensualite * 100) / 100).toBe(1109.2);
    expect(Math.round(detail.capitalRestantDu * 100) / 100).toBe(160617.53);
    expect(detail.mensualiteForcee).toBe(false);
    expect(detail.dateFin).toBe("2041-01-01");
  });

  it("une valeur saisie est FORCÉE, et le calcul reste servi à côté", () => {
    /** Sinon le conseiller croit lire un calcul. */
    const detail = detailCredit({ ...CREDIT, mensualite: "1 200" }, P, AU);
    expect(detail.mensualite).toBe(1200);
    expect(detail.mensualiteForcee).toBe(true);
    expect(Math.round(detail.mensualiteCalculee * 100) / 100).toBe(1109.2);
  });

  it("un écart avec le CRD saisi est signalé, la valeur saisie reste", () => {
    const loin = detailCredit(
      { ...CREDIT, capital_restant_du: "120 000", date_valorisation: "2026-01-01" }, P, AU,
    );
    expect(loin.ecartCrdSignale).toBe(true);
    expect(loin.capitalRestantDu).toBe(120000);
  });

  it("un in fine ne sert que les intérêts", () => {
    const detail = detailCredit(
      { ...CREDIT, nature: "in_fine", duree_mois: "120", date_deblocage: "2021-01-01" }, P, AU,
    );
    expect(Math.round(detail.mensualite * 100) / 100).toBe(500);
    expect(detail.capitalRestantDu).toBe(200000);
  });
});

/* Le coût total, décomposé : `coutTotal`
 * (existant) ne portait que les intérêts, le nom prêtait à confusion. Ces
 * trois valeurs le complètent, sans rien y changer. */
describe("Le coût total du crédit, l'assurance totale et le montant remboursé", () => {
  it("l'assurance totale multiplie la prime par la durée", () => {
    const detail = detailCredit(
      { ...CREDIT, assurance: { prime_mensuelle: "60" } }, P, AU,
    );
    expect(detail.assuranceTotale).toBe(60 * 240);
  });

  it("sans assurance, l'assurance totale est nulle mais connue", () => {
    /** Zéro n'est pas une absence : la durée est connue, l'assurance
     *  totale se calcule, elle vaut zéro. */
    const detail = detailCredit(CREDIT, P, AU);
    expect(detail.assuranceTotale).toBe(0);
  });

  it("sans durée, l'assurance totale ne se calcule pas", () => {
    const detail = detailCredit(
      { ...CREDIT, duree_mois: "", assurance: { prime_mensuelle: "60" } }, P, AU,
    );
    expect(detail.assuranceTotale).toBeNull();
  });

  it("le coût total du crédit additionne intérêts et assurance", () => {
    const detail = detailCredit(
      { ...CREDIT, assurance: { prime_mensuelle: "60" } }, P, AU,
    );
    expect(detail.coutTotalCredit).toBe(detail.coutTotal! + detail.assuranceTotale!);
  });

  it("le montant total remboursé additionne le capital et le coût total", () => {
    const detail = detailCredit(
      { ...CREDIT, assurance: { prime_mensuelle: "60" } }, P, AU,
    );
    expect(detail.montantTotalRembourse).toBe(200000 + detail.coutTotalCredit!);
  });

  it("sans reconstitution possible, les deux totaux restent nuls", () => {
    const minimal: Credit = {
      id: "c1", type: "consommation", titulaire: "foyer",
      capital_restant_du: "8 000", mensualite: "250",
    };
    const detail = detailCredit(minimal, P, AU);
    expect(detail.coutTotalCredit).toBeNull();
    expect(detail.montantTotalRembourse).toBeNull();
  });
});

describe("Rien n'est bloquant", () => {
  it("un crédit à trois champs reste valide, et dit ce qui manque", () => {
    const minimal: Credit = {
      id: "c1", type: "consommation", titulaire: "foyer",
      capital_restant_du: "8 000", mensualite: "250",
    };
    const detail = detailCredit(minimal, P, AU);
    expect(detail.capitalRestantDu).toBe(8000);
    expect(detail.mensualite).toBe(250);
    expect(detail.reconstituable).toBe(false);
    expect(detail.champsManquants).toContain("capital_initial");
  });

  it("un crédit immobilier sans bien financé est signalé", () => {
    /** Un passif en face de rien fait mentir l'actif net. */
    expect(champsManquants({ id: "c", type: "immo_locatif", titulaire: "foyer" }))
      .toContain("bien_id");
    expect(champsManquants({ id: "c", type: "auto", titulaire: "foyer" }))
      .not.toContain("bien_id");
  });
});

describe("Les deux taux d'endettement", () => {
  it("le bancaire pondère les revenus locatifs, le brut non", () => {
    const resume = syntheseCredits([CREDIT], P, { netRecurrent: 60000, netLocatif: 12000 }, AU);
    expect(Math.round(resume.tauxEndettementPct! * 100) / 100).toBe(22.18);
    expect(Math.round(resume.tauxEndettementBancairePct! * 100) / 100).toBe(23.6);
  });

  it("la capacité résiduelle dit aussi le dépassement", () => {
    const resume = syntheseCredits(
      [{ ...CREDIT, capital_initial: "1 500 000", duree_mois: "300" }],
      P, { netRecurrent: 240000, netLocatif: 0 }, AU,
    );
    expect(Math.round(resume.tauxEndettementPct! * 100) / 100).toBe(35.57);
    expect(resume.capaciteResiduelleMensuelle!).toBeLessThan(0);
  });
});

describe("L'échéancier", () => {
  it("dit quelle mensualité se libère, et quand", () => {
    const resume = syntheseCredits([
      CREDIT,
      { ...CREDIT, id: "auto", type: "auto", bien_id: null, libelle: "Auto",
        capital_initial: "20 000", duree_mois: "60" },
    ], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    expect(resume.echeancier.map((e) => e.creditId)).toEqual(["auto", "c1"]);
    expect(Math.round(resume.echeancier[1].cumulee * 100) / 100)
      .toBe(Math.round(resume.mensualitesAvecAssurance * 100) / 100);
  });
});

describe("Périodicité et endettement", () => {
  /* Miroir du test de `bilan_credits` : une
     échéance trimestrielle n'est pas une mensualité. Additionnée telle
     quelle, elle multipliait le taux d'endettement par trois. */
  const credit = (periodicite: string) => ({
    id: periodicite, type: "professionnel", titulaire: "foyer" as const,
    nature: "amortissable", periodicite,
    capital_initial: "120 000", taux_nominal_pct: "2",
    duree_mois: "120", date_deblocage: "2024-01-01",
  });
  const revenus = { netRecurrent: 120000, netLocatif: 0 };

  it("ramène l'échéance au mois avant de l'additionner", () => {
    const mensuel = syntheseCredits(
      [credit("mensuelle") as never], P, revenus, new Date("2026-08-27"),
    );
    const trimestriel = syntheseCredits(
      [credit("trimestrielle") as never], P, revenus, new Date("2026-08-27"),
    );

    expect(
      Math.abs(mensuel.mensualitesTotales - trimestriel.mensualitesTotales),
    ).toBeLessThan(20);
    expect(
      Math.abs(
        (mensuel.tauxEndettementPct ?? 0) - (trimestriel.tauxEndettementPct ?? 0),
      ),
    ).toBeLessThan(0.3);
  });

  it("sert quand même l'échéance brute, celle que la banque prélève", () => {
    const [ligne] = syntheseCredits(
      [credit("trimestrielle") as never], P, revenus, new Date("2026-08-27"),
    ).lignes;

    expect(ligne.mensualite).toBeGreaterThan(ligne.mensualiteEquivalente * 2.5);
    expect(ligne.echeancesParAn).toBe(4);
  });
});

/* --- Le passif du foyer, celui de la tuile « Patrimoine net » ------------
 *
 * L'écran sommait
 * `creditsEnCours` et les cases des biens en ignorant la liste `credits`.
 * Sur un dossier, 411 000 € annoncés en rendez-vous contre 224 989 € sur
 * le document signé. */

describe("Le passif du foyer", () => {
  it("déduit les crédits du bloc, que l'écran ignorait", () => {
    const passif = passifDuBilan([CREDIT], [{ creditRestant: "" }], P, AU);
    expect(Math.round(passif * 100) / 100).toBe(160617.53);
  });

  it("la case d'un bien financé par un crédit du bloc ne compte pas deux fois", () => {
    /** Même règle qu'au serveur (`donnees_bilan._passif`) : le bien rang 0
     *  est désigné par `bien:0`, sa case est ignorée. */
    const credit = { ...CREDIT, bien_id: "bien:0" };
    const biens = [{ creditRestant: "150 000" }];
    expect(Math.round(passifDuBilan([credit], biens, P, AU) * 100) / 100)
      .toBe(160617.53);
  });

  it("la case d'un bien dont aucun crédit ne parle reste comptée", () => {
    const credit = { ...CREDIT, bien_id: "bien:0" };
    const biens = [{ creditRestant: "150 000" }, { creditRestant: "40 000" }];
    expect(Math.round(passifDuBilan([credit], biens, P, AU) * 100) / 100)
      .toBe(200617.53);
  });

  it("sans référentiel chargé, le capital restant dû se calcule quand même", () => {
    /** La tuile ne doit pas afficher un net faux le temps que le
     *  référentiel arrive : seule l'alerte d'écart de CRD attend. */
    expect(passifDuBilan([CREDIT], [], undefined, AU))
      .toBe(passifDuBilan([CREDIT], [], P, AU));
  });

  it("sans aucun crédit, le passif est celui des cases des biens", () => {
    expect(passifDuBilan([], [{ creditRestant: "80 000" }], P, AU)).toBe(80000);
  });

  it("un crédit rattaché qui ne connaît pas son CRD laisse compter la case du bien", () => {
    /** Maison à 320 000 € de CRD, crédit
     *  rattaché sans date de déblocage. Le passif tombait à 0 et le net
     *  gagnait 320 000 € le temps de compléter le crédit. */
    const incomplet = { ...CREDIT, bien_id: "bien:0", date_deblocage: "" };
    expect(passifDuBilan([incomplet], [{ creditRestant: "320 000" }], P, AU)).toBe(320000);
  });

  it("un crédit rattaché au CRD saisi fait foi, même sans date de déblocage", () => {
    const saisi = {
      ...CREDIT, bien_id: "bien:0", date_deblocage: "",
      capital_restant_du: "300000", date_valorisation: "2026-01-01",
    };
    expect(passifDuBilan([saisi], [{ creditRestant: "320 000" }], P, AU)).toBe(300000);
  });
});

/* Corpus partagé avec `backend/tests/test_bilan_credits.py`. */
const CORPUS_SOCLE = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
).credits as {
  credits_termines: { au: string; cas: { nom: string; credit: Credit; termine: boolean }[] };
  capital_vieilli: {
    cas: {
      nom: string; credit: Credit; au: string; crd: number;
      recalcule: boolean; sous_interets: boolean;
    }[];
  };
};

/** Le jour dit, à minuit LOCAL : le calcul lit la date du fuseau de l'écran. */
const jour = (iso: string) => {
  const [a, m, j] = iso.split("-").map(Number);
  return new Date(a, m - 1, j);
};

describe("Un crédit terminé ne pèse plus (socle credit_en_cours)", () => {
  it.each(CORPUS_SOCLE.credits_termines.cas.map((c) => [c.nom, c] as const))(
    "%s", (_n, cas) => {
      expect(detailCredit(cas.credit, P, jour(CORPUS_SOCLE.credits_termines.au)).termine)
        .toBe(cas.termine);
    },
  );

  it("ses échéances sortent de l'endettement et de l'échéancier, la ligne reste", () => {
    /** Un prêt auto remboursé faisait 30 %
     *  d'endettement au lieu de 20 %. */
    const auto: Credit = {
      id: "auto", type: "auto", titulaire: "foyer", mensualite: "500", date_fin: "2025-06-01",
    };
    const s = syntheseCredits([CREDIT, auto], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    expect(s.lignes.map((l) => l.termine)).toEqual([false, true]);
    expect(Math.round(s.mensualitesTotales * 100) / 100).toBe(1109.2);
    expect(Math.round((s.tauxEndettementPct ?? 0) * 100) / 100).toBe(22.18);
    expect(s.echeancier.map((e) => e.creditId)).toEqual(["c1"]);
  });
});

describe("Le capital saisi vieillit depuis sa date (socle capital_restant_a_date)", () => {
  it.each(CORPUS_SOCLE.capital_vieilli.cas.map((c) => [c.nom, c] as const))(
    "%s", (_n, cas) => {
      const detail = detailCredit(cas.credit, P, jour(cas.au));
      expect(Math.round(detail.capitalRestantDu * 100) / 100).toBe(cas.crd);
      expect(detail.capitalRestantDuRecalcule).toBe(cas.recalcule);
      expect(detail.echeanceSousInterets).toBe(cas.sous_interets);
      expect(detail.ecartCrdSignale).toBe(false);
    },
  );

  it("l'alerte d'écart compare deux chiffres du même jour", () => {
    const lu = Math.round(capitalRestantDu(200000, tauxDePeriode(3, "mensuelle"), 240, 36));
    const detail = detailCredit(
      { ...CREDIT, capital_restant_du: String(lu), date_valorisation: "2024-01-01" }, P, AU,
    );
    expect(detail.capitalRestantDuRecalcule).toBe(true);
    expect(Math.round(detail.capitalRestantDu))
      .toBe(Math.round(detail.capitalRestantDuCalcule ?? 0));
    expect(detail.ecartCrdSignale).toBe(false);
  });
});

/* Corpus de calculs partagé
   avec `backend/tests/test_bilan_credits.py`. */
const CORPUS_A_DATE = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
).credits.a_date as {
  cas: {
    nom: string; credit: Credit; au: string; mensualite: number; crd: number;
    crd_calcule: number | null; en_cours: boolean; date_fin?: string;
    recalcule?: boolean; ecart_signale?: boolean;
    apres_differe?: { mensualite: number; a_partir_du: string } | null;
    manquants?: string[];
  }[];
};

describe("différés, début futur, date de fin", () => {
  it.each(CORPUS_A_DATE.cas.map((c) => [c.nom, c] as const))("%s", (_n, cas) => {
    const detail = detailCredit(cas.credit, P, jour(cas.au));
    expect(Math.round(detail.mensualite * 100) / 100).toBe(cas.mensualite);
    expect(Math.round(detail.capitalRestantDu * 100) / 100).toBe(cas.crd);
    const calcule = detail.capitalRestantDuCalcule;
    expect(calcule === null ? null : Math.round(calcule * 100) / 100).toBe(cas.crd_calcule);
    expect(!detail.termine && !detail.aVenir).toBe(cas.en_cours);
    if (cas.date_fin) expect(detail.dateFin).toBe(cas.date_fin);
    if (cas.recalcule !== undefined) expect(detail.capitalRestantDuRecalcule).toBe(cas.recalcule);
    if (cas.ecart_signale !== undefined) expect(detail.ecartCrdSignale).toBe(cas.ecart_signale);
    if (cas.manquants !== undefined) expect(detail.champsManquants).toEqual(cas.manquants);
    if (cas.apres_differe !== undefined) {
      const apres = detail.apresDiffere;
      expect(apres === null ? null : {
        mensualite: Math.round(apres.mensualiteAvecAssuranceEquivalente * 100) / 100, a_partir_du: apres.aPartirDu,
      }).toEqual(cas.apres_differe);
    }
  });

  it("un crédit incomplet ne fausse plus l'endettement (201 159,92 €/mois avant)", () => {
    const vrai: Credit = { ...CREDIT, taux_nominal_pct: "3.5" };
    const seul: Credit = {
      id: "c2", type: "consommation", titulaire: "foyer", capital_initial: "200000",
      taux_nominal_pct: "3.5", duree_mois: "0", date_deblocage: "2021-01-01",
    };
    const s = syntheseCredits([vrai, seul], P, { netRecurrent: 60000, netLocatif: 0 }, AU);
    expect(Math.round(s.mensualitesTotales * 100) / 100).toBe(1159.92);
    expect(Math.round((s.tauxEndettementPct ?? 0) * 100) / 100).toBe(23.2);
  });

  it("un crédit qui n'a pas commencé ne pèse ni au passif ni dans l'endettement", () => {
    const futur: Credit = { ...CREDIT, date_deblocage: "2027-03-01" };
    const s = syntheseCredits([futur], P, { netRecurrent: 60000, netLocatif: 0 }, jour("2026-11-24"));
    expect(s.passifTotal).toBe(0);
    expect(s.mensualitesTotales).toBe(0);
    expect(s.echeancier).toEqual([]);
  });
});

describe("l'échéancier pendant un différé", () => {
  it("libère l'échéance d'après le différé ; l'endettement reste sur celle de la période", () => {
    const total: Credit = { ...CREDIT, id: "t", date_deblocage: "2025-01-01", nature: "differe_total", differe_mois: "24" };
    const partiel: Credit = { ...CREDIT, id: "p", date_deblocage: "2025-01-01", nature: "differe_partiel", differe_mois: "24" };
    const s = syntheseCredits([total, partiel], P, { netRecurrent: 60000, netLocatif: 0 }, jour("2026-11-24"));
    expect(Object.fromEntries(s.echeancier.map((e) => [e.creditId, Math.round(e.mensualiteLiberee * 100) / 100])))
      .toEqual({ t: 1273.52, p: 1199.45 });
    expect(Math.round(s.mensualitesTotales * 100) / 100).toBe(500);
  });
});

describe("un crédit stocké en nombres (import, script) ne fait rien planter", () => {
  it("taux 0, durée, capital, échéance, différé et durée restante en nombres : chaque lecteur répond", async () => {
    const enNombres = {
      id: "c1", type: "consommation", titulaire: "foyer", capital_initial: 50000, duree_mois: 240,
      date_deblocage: "2020-01-01", taux_nominal_pct: 0,
    } as unknown as Credit;
    const au = jour("2026-11-24");
    // 50 000 € à 0 % sur 240 mois, 82 échéances payées : 32 916,67 € dus (le serveur le dit déjà).
    expect(Math.round(passifDuBilan([enNombres], [], P, au) * 100) / 100).toBe(32916.67);
    const autres = [
      { ...enNombres, id: "c2", mensualite: 300, differe_mois: 12, nature: "differe_partiel" },
      { ...enNombres, id: "c3", nature: "in_fine", duree_restante_mois: 0, capital_restant_du: 40000 },
    ] as unknown as Credit[];
    for (const credit of [enNombres, ...autres]) {
      expect(() => detailCredit(credit, P, au)).not.toThrow();
      expect(() => champsManquants(credit)).not.toThrow();
    }
    expect(() => syntheseCredits([enNombres, ...autres], P, { netRecurrent: 60000, netLocatif: 0 }, au)).not.toThrow();
  });
});
