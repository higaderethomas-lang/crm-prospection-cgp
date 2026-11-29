/**
 * Périmètre fiscal : écarts chiffrés des calculs et de la conformité
 * (emploi à domicile compté deux fois dans la jauge des niches). Chaque cas
 * porte son chiffre attendu, avec le chiffre faux d'avant en commentaire.
 * Paramètres : revenus 2025 (aide-mémoire DGFiP, brochure IR 2026).
 */
import { describe, expect, it } from "vitest";

import { totalNiches } from "@/lib/bilan-fiscalite";
import {
  abattementsDuFoyer, lignesDuBilan, netEstimeDepuisBrut, regimeParDefaut, synthese, type LigneRevenu, type ParametresBilan,
} from "@/lib/bilan-revenus";
import { decoteDuFoyer, deductionsRetenues, impotEstime, revenuImposableEstime } from "@/lib/estimation-impot";
import { partsDeBaseDuFoyer, plafonnementDuQuotient } from "@/lib/parts-fiscales";
import { versementsPerDeLAnnee } from "@/lib/versements-per";
import { plafondDuDernierAvis, proposerPlafondsDeLAvis } from "@/components/crm/PlafondEpargneRetraiteCard";
import type { PropositionExtraction } from "@/lib/api-types";

const BAREME = [
  { jusqu_a_euros: 11600, taux_pct: 0 }, { jusqu_a_euros: 29579, taux_pct: 11 },
  { jusqu_a_euros: 84577, taux_pct: 30 }, { jusqu_a_euros: 181917, taux_pct: 41 },
  { jusqu_a_euros: null, taux_pct: 45 },
];
const DECOTE = {
  seuil_celibataire_euros: 1982, seuil_couple_euros: 3277,
  montant_celibataire_euros: 897, montant_couple_euros: 1483, taux_pct: 45.25,
};
const QF = { demi_part_euros: 1807, parent_isole_euros: 4262, veuf_euros: 2011, invalidite_euros: 1801 };

const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    pensions_retraites: { abattement_pct: 10, plancher_euros: 454, plafond_euros: 4439 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
    micro_bic_vente: { abattement_pct: 71, plancher_euros: 305 },
    prelevements_sociaux_pct: 18.6,
    prelevements_sociaux_derogatoires_pct: 17.2,
    cotisations_salariales_pct: 22,
  },
};

const salaire = (net: string, titulaire: LigneRevenu["titulaire"] = "personne1", id = "s"): LigneRevenu => ({
  id, titulaire, categorie: "traitements_salaires", montant_net: net,
});
const imposableEstime = (saisies: LigneRevenu[], biens: Parameters<typeof lignesDuBilan>[1] = []) =>
  revenuImposableEstime(synthese(lignesDuBilan(saisies, biens), P).details, 0);

describe("la décote entre dans l'impôt estimé", () => {
  it("couple, 2 parts, 40 000 € : 1 848 - (1 483 - 45,25 % x 1 848) = 1 201 € (1 848 avant)", () => {
    expect(impotEstime(40000, 2, BAREME, null, decoteDuFoyer(DECOTE, true))).toBe(1201);
  });

  it("célibataire, 20 000 € : 924 - (897 - 45,25 % x 924) = 445 € (924 avant)", () => {
    expect(impotEstime(20000, 1, BAREME, null, decoteDuFoyer(DECOTE, false))).toBe(445);
  });

  it("au-dessus du seuil, rien ne change ; la décote ne rend jamais un impôt négatif", () => {
    expect(impotEstime(40000, 1, BAREME, null, decoteDuFoyer(DECOTE, false))).toBe(5104);
    // 13 000 € : 154 € d'impôt brut, décote 827 € : 0.
    expect(impotEstime(13000, 1, BAREME, null, decoteDuFoyer(DECOTE, false))).toBe(0);
  });

  it("le réglage incomplet ne décote pas", () => {
    expect(decoteDuFoyer(undefined, true)).toBeNull();
    expect(decoteDuFoyer({ ...DECOTE, taux_pct: 0 }, false)).toBeNull();
  });
});

describe("le plafonnement du quotient joue aussi sans situation saisie", () => {
  const deuxEnfants = [{ aCharge: true }, { aCharge: true }];

  it("3 parts et 2 enfants, situation vide : parts de base 2, plafond 3 614 €", () => {
    expect(partsDeBaseDuFoyer({ situation: "", enfants: deuxEnfants, parts: 3 })).toBe(2);
    expect(plafonnementDuQuotient({ situation: "", enfants: deuxEnfants, parentIsole: false, parts: 3 }, QF))
      .toEqual({ partsDeBase: 2, plafond: 3614 });
  });

  it("150 000 € à 3 parts sans situation : 27 594 € (24 312 sans plafonnement avant)", () => {
    const plafonnement = plafonnementDuQuotient({ situation: "", enfants: deuxEnfants, parentIsole: false, parts: 3 }, QF);
    expect(impotEstime(150000, 3, BAREME, plafonnement)).toBe(27594);
  });

  it("1 part sans situation : une personne seule, rien à plafonner", () => {
    expect(partsDeBaseDuFoyer({ situation: "", enfants: [], parts: 1 })).toBe(1);
    expect(plafonnementDuQuotient({ situation: "", enfants: [], parentIsole: false, parts: 1 }, QF)).toBeNull();
  });

  it("2 parts pour 2 enfants sans situation : une personne seule, plafond de 2 demi-parts", () => {
    expect(plafonnementDuQuotient({ situation: "", enfants: deuxEnfants, parentIsole: false, parts: 2 }, QF))
      .toEqual({ partsDeBase: 1, plafond: 3614 });
  });
});

describe("un rachat d'assurance-vie va au PFU par défaut, hors barème", () => {
  it("salaire net de 40 000 € et rachat de 30 000 € : 36 000 € imposables au barème (66 000 avant)", () => {
    const rachat: LigneRevenu = { id: "r", titulaire: "personne1", categorie: "rachats_assurance_vie", montant_brut: "30000" };
    const imposable = imposableEstime([salaire("40000"), rachat]);
    expect(imposable).toBe(36000);
    expect(impotEstime(imposable!, 1, BAREME, null)).toBe(3904);
    expect(regimeParDefaut("rachats_assurance_vie", 30000)).toBe("pfu");
  });
});

describe("le régime de droit d'un bien sans régime choisi", () => {
  it("nu, foyer au-dessus de 15 000 € : réel AVEC les charges saisies, 14 000 € (20 000 avant)", () => {
    const bien = { description: "T3", loyerAnnuel: "20000", chargesDeductibles: "6000", attribution: "personne1" };
    expect(imposableEstime([salaire("40000")], [bien])).toBe(50000);
    const [ligne] = lignesDuBilan([], [bien]);
    expect(ligne).toMatchObject({ regime: "reel", abattement: "frais_reels", frais_reels: "6000" });
  });

  it("nu, sous le seuil : micro-foncier, les charges saisies ne se déduisent pas", () => {
    const bien = { description: "Studio", loyerAnnuel: "10000", chargesDeductibles: "6000", attribution: "personne1" };
    expect(imposableEstime([], [bien])).toBe(7000);
  });

  it("meublé de 10 000 € : micro-BIC à 50 %, 5 000 € (10 000 avant)", () => {
    const meuble = { description: "Meublé", loyerAnnuel: "10000", regimeLocatif: "bic", attribution: "personne1" };
    expect(imposableEstime([salaire("40000")], [meuble])).toBe(41000);
    expect(lignesDuBilan([], [meuble])[0].regime).toBe("micro_bic");
  });

  it("meublés du foyer au-dessus de 77 700 € : réel avec les charges saisies", () => {
    const meuble = { description: "Résidence", loyerAnnuel: "80000", chargesDeductibles: "20000", regimeLocatif: "bic", attribution: "personne1" };
    expect(imposableEstime([], [meuble])).toBe(60000);
  });

  it("un régime choisi sur le bien prime toujours", () => {
    const micro = { description: "T3", loyerAnnuel: "20000", chargesDeductibles: "6000", regimeFiscalLoyers: "micro" as const, attribution: "personne1" };
    expect(imposableEstime([], [micro])).toBe(14000);
  });
});

describe("une ligne foncière saisie, régime revu sur le foyer, net sans prélèvements sociaux", () => {
  const scpi = (regime?: string): LigneRevenu => ({
    id: "f", titulaire: "personne1", categorie: "fonciers", montant_net: "5000", ...(regime ? { regime } : {}),
  });

  it("SCPI de 5 000 € sans régime (fiche d'avant) : micro-foncier, 3 500 € (5 000 avant)", () => {
    expect(imposableEstime([scpi()])).toBe(3500);
  });

  it("SCPI de 5 000 € au micro et bien de 12 000 € : foyer à 17 000 €, les deux au réel", () => {
    const bien = { description: "T2", loyerAnnuel: "12000", attribution: "personne1" };
    // Avant : SCPI au micro (3 500) et bien au réel (12 000), 15 500.
    expect(imposableEstime([scpi("micro_foncier")], [bien])).toBe(17000);
  });

  it("le net d'une ligne foncière ne retire plus les 17,2 % : 10 000 € (8 280 avant)", () => {
    const [foncier] = synthese([
      { id: "b", titulaire: "personne1", categorie: "fonciers", regime: "reel", montant_brut: "10000" },
    ], P).details;
    /* Le net estimé d'un brut seul ne compte pas (0) ; son estimation reste
       le brut entier. */
    expect([foncier.net, foncier.netEstime]).toEqual([0, true]);
    expect(netEstimeDepuisBrut(10000, "fonciers", P)).toBe(10000);
  });
});

describe("le seuil du micro-BIC de vente est 188 700 €", () => {
  it("BIC de vente à 100 000 € : micro-BIC (le réel avant) ; au-dessus de 188 700 € : le réel", () => {
    expect(regimeParDefaut("bic", 100000, "vente")).toBe("micro_bic");
    expect(regimeParDefaut("bic", 200000, "vente")).toBe("reel");
    expect(regimeParDefaut("bic", 100000)).toBe("reel");
  });
});

describe("des salaires rattachés au foyer d'un couple ont deux plafonds", () => {
  it("2 x 160 000 € au foyer d'un couple : 29 110 € d'abattement, 290 890 € imposables (305 445 avant)", () => {
    const lignes = [salaire("160000", "foyer", "a"), salaire("160000", "foyer", "b")];
    const total = abattementsDuFoyer(lignes, P, true).reduce((t, c) => t + c.montant, 0);
    expect(total).toBe(29110);
    expect(synthese(lignes, P, true).foyer.imposable).toBe(290890);
  });

  it("au foyer d'un couple, sous le double plafond : 10 %", () => {
    expect(abattementsDuFoyer([salaire("200000", "foyer")], P, true)[0].montant).toBe(20000);
  });

  /* Jamais pour une personne seule. */
  it("célibataire, 200 000 € au foyer : un seul plafond, 14 555 € (20 000 avant), 185 445 € imposables", () => {
    expect(abattementsDuFoyer([salaire("200000", "foyer")], P)[0].montant).toBe(14555);
    expect(synthese([salaire("200000", "foyer")], P).foyer.imposable).toBe(185445);
  });
});

describe("les versements PER de l'année", () => {
  const per = (extra: Record<string, unknown> = {}) => ({
    type: "PER individuel", attribution: "personne1", versementsReguliers: "oui" as const, versementMensuel: "300", ...extra,
  });

  it("titulaire de 71 ans : aucun versement déductible (3 600 € avant)", () => {
    expect(versementsPerDeLAnnee([per()], 2026, () => "10/03/1955")).toEqual([]);
  });

  it("70 ans le 15 juin 2026 : mensualités de janvier à juin, complémentaire d'avant ses 70 ans seulement", () => {
    const p = per({ versementsComplementaires: [{ montant: "1000", date: "2026-03-01" }, { montant: "2000", date: "2026-07-01" }] });
    expect(versementsPerDeLAnnee([p], 2026, () => "15/06/1956")).toEqual([{ cle: "per:0:personne1", montant: 2800 }]);
  });

  it("PER ouvert le 2026-09-01 à 200 €/mois, 1 000 € à l'ouverture : 4 x 200 + 1 000 = 1 800 € (2 400 avant)", () => {
    const p = per({ versementMensuel: "200", dateOuverture: "01/09/2026", totalVersements: "1000" });
    expect(versementsPerDeLAnnee([p], 2026)).toEqual([{ cle: "per:0:personne1", montant: 1800 }]);
  });

  it("ouvert avant l'année : 12 mensualités, le versement initial n'est pas de l'année ; ouvert plus tard : rien", () => {
    expect(versementsPerDeLAnnee([per({ dateOuverture: "2025-05-01", totalVersements: "1000" })], 2026)[0].montant).toBe(3600);
    expect(versementsPerDeLAnnee([per({ dateOuverture: "2027-01-01" })], 2026)).toEqual([]);
  });

  it("plafond saisi du titulaire : la déduction s'y borne ; sans plafond saisi, rien ne borne", () => {
    const lignes = [
      { dispositif: "Versements PER", montant: "40000", anneeFin: "", remplace: "per:0:personne1" },
      { dispositif: "Pensions alimentaires", montant: "3000", anneeFin: "" },
    ];
    // 40 000 € versés pour 20 000 € de plafonds : 23 000 € déduits (43 000 avant).
    expect(deductionsRetenues(lignes, () => 20000, 2026)).toBe(23000);
    expect(deductionsRetenues(lignes, () => null, 2026)).toBe(43000);
  });
});

describe("le plafond PER de l'avis se propose année par année", () => {
  const proposition = (champ: string, valeur: string): PropositionExtraction => ({
    id: champ, piece_id: "avis2025", nom_fichier: "avis.pdf", champ, champ_cible: false, valeur,
    statut: "proposee", cree_le: "2026-08-17T10:00:00Z", traite_le: null,
  });

  it("le détail du tableau de l'avis va dans la case de chaque année, jamais le total", () => {
    const lu = plafondDuDernierAvis([
      proposition("plafond_epargne_retraite", "13130"),
      proposition("plafond_epargne_retraite_par_annee", '{"2023": "2150", "2024": "2310", "2025": "2490", "2026": "6180"}'),
      proposition("annee_revenus", "2025"),
    ])!;
    expect(proposerPlafondsDeLAvis(lu)).toEqual({
      declarant1: { "2023": "2150", "2024": "2310", "2025": "2490", "2026": "6180" }, declarant2: null,
    });
  });

  it("sans détail, le total (reliquats compris) ne se pose dans aucune case", () => {
    const lu = plafondDuDernierAvis([proposition("plafond_epargne_retraite", "13130"), proposition("annee_revenus", "2025")])!;
    expect(proposerPlafondsDeLAvis(lu)).toBeNull();
  });
});

describe("Conformité : l'emploi à domicile ne compte qu'une fois dans la jauge des niches", () => {
  it("3 000 € de salariés à domicile et une ligne « Emploi à domicile » de 1 500 € : 1 500 € (3 000 avant)", () => {
    const ligne = { dispositif: "Emploi à domicile", montant: "1500", anneeFin: "" };
    expect(totalNiches([ligne], 3000, Number, 2026)).toBe(1500);
    expect(totalNiches([], 3000, Number, 2026)).toBe(1500);
  });
});
