/**
 * Les revenus par catégorie fiscale, côté écran.
 *
 * LE POINT CENTRAL DE CE FICHIER : `tools/cas_reference_bilan.json` est lu
 * ici ET par `backend/tests/test_bilan_revenus.py`. Le front calcule pour
 * afficher en direct pendant la saisie, le serveur pour les documents, les
 * filtres et la base client. Sans ce corpus commun, les deux dériveraient
 * et le bilan dirait deux choses selon l'écran qui le regarde.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { foyerADeuxParts } from "@/lib/parts-fiscales";
import {
  abattement, doublons, lignesDerivees, netEstimeDepuisBrut,
  lignesDuBilan, synthese, BIC, BNC, FONCIERS, PLUS_VALUES, RCM_DIVIDENDES,
  TRAITEMENTS_SALAIRES, type LigneRevenu, type ParametresBilan,
} from "@/lib/bilan-revenus";

/** Les valeurs par défaut du produit, recopiées du serveur pour les tests seulement :
 *  en vrai ils arrivent par `GET /referentiel/bilan`, jamais en dur. */
const P: ParametresBilan = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    pensions_retraites: { abattement_pct: 10, plancher_euros: 454, plafond_euros: 4439 },
    micro_bnc: { abattement_pct: 34, plancher_euros: 305 },
    micro_bic_vente: { abattement_pct: 71, plancher_euros: 305 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
    micro_bic_tourisme_classe: { abattement_pct: 50, plancher_euros: 305 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    micro_ba: { abattement_pct: 87, plancher_euros: 0 },
    dividendes_bareme: { abattement_pct: 40, plancher_euros: 0 },
    prelevements_sociaux_pct: 18.6,
    prelevements_sociaux_derogatoires_pct: 17.2,
    cotisations_salariales_pct: 22,
    prelevements_pensions_pct: 9.1,
    bareme_ir_1_part: [
      { jusqu_a_euros: 11600, taux_pct: 0 },
      { jusqu_a_euros: 29579, taux_pct: 11 },
      { jusqu_a_euros: 84577, taux_pct: 30 },
      { jusqu_a_euros: 181917, taux_pct: 41 },
      { jusqu_a_euros: null, taux_pct: 45 },
    ],
  },
};

const CORPUS = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
) as {
  revenus: { nom: string; ligne: LigneRevenu; abattement: number; imposable: number }[];
  revenus_du_foyer: {
    cas: { nom: string; situation?: string; lignes: LigneRevenu[]; abattements: number[]; total: number }[];
  };
};

const auCentime = (valeur: number) => Math.round(valeur * 100) / 100;

describe("Les cas de référence, partagés avec le serveur", () => {
  it("le corpus est bien chargé et couvre les catégories qui comptent", () => {
    expect(CORPUS.revenus.length).toBeGreaterThanOrEqual(15);
  });

  it.each(CORPUS.revenus.map((cas) => [cas.nom, cas] as const))(
    "%s",
    (_nom, cas) => {
      const calcul = abattement(cas.ligne, P);
      expect(Math.round(calcul.montant * 100) / 100).toBe(cas.abattement);
      expect(Math.round(calcul.base_imposable * 100) / 100).toBe(cas.imposable);
    },
  );

  /* Les forfaits de 10 % se bornent sur le foyer, pas ligne à ligne. */
  it.each(CORPUS.revenus_du_foyer.cas.map((cas) => [cas.nom, cas] as const))(
    "foyer : %s",
    (_nom, cas) => {
      const s = synthese(cas.lignes, P, foyerADeuxParts(cas.situation ?? ""));
      const montants = s.details.map((d) => auCentime(d.abattement.montant));
      expect(montants).toEqual(cas.abattements);
      expect(auCentime(montants.reduce((a, b) => a + b, 0))).toBe(cas.total);
      const nets = cas.lignes.reduce((a, l) => a + Number(l.montant_net), 0);
      expect(auCentime(s.foyer.imposable)).toBe(auCentime(nets - cas.total));
    },
  );
});

/* L'écran ne doit pas lire 0 quand l'imprimé lit 50 000 € (TMI 11 % contre 30 %). */
describe("un montant stocké en nombre", () => {
  it("compte comme saisi, à l'écran comme à l'imprimé", () => {
    const ligne = { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: 50000 } as unknown as LigneRevenu;
    const s = synthese([ligne], P);
    expect(s.foyer.net).toBe(50000);
    expect(s.foyer.imposable).toBe(45000);
  });
});

describe("Les prélèvements sociaux suivent l'assiette (LFSS 2026)", () => {
  /* Le net d'une ligne foncière est le revenu avant impôt, comme le loyer
     remonté d'un bien : pas de 17,2 % retirés. */
  it("18,6 % en cas général, rien sur les fonciers", () => {
    /* L'estimation ne compte pas comme net (0, marqué estimé) ; ses taux se
       lisent sur `netEstimeDepuisBrut`. */
    expect(netEstimeDepuisBrut(10000, RCM_DIVIDENDES, P)).toBeCloseTo(8140, 2);
    expect(netEstimeDepuisBrut(10000, FONCIERS, P)).toBe(10000);
    const [foncier] = synthese([
      { id: "b", titulaire: "personne1", categorie: FONCIERS, regime: "reel", montant_brut: "10000" },
    ], P).details;
    expect([foncier.net, foncier.netEstime]).toEqual([0, true]);
  });
});

describe("seuls les revenus du patrimoine remontent", () => {
  const societe = {
    id: "s1", nom: "Bellerive Gestion", attribution: "personne1",
    statutSocialDirigeant: "TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)",
    remunerationDirigeant: "80 000", dividendesPercus: "20 000",
  };

  it("la rémunération et les dividendes du bilan société ne remontent plus", () => {
    /** Les biens seuls sont une source : une société passée par erreur n'est pas lue. */
    expect(lignesDerivees([societe] as never)).toEqual([]);
    expect(lignesDuBilan([], [])).toEqual([]);
  });

  it("le régime choisi sur le bien commande la ligne de revenu", () => {
    const [a, b, c] = lignesDerivees([
      { description: "A", loyerAnnuel: "20000", regimeFiscalLoyers: "micro" },
      { description: "B", loyerAnnuel: "10000", regimeLocatif: "bic", regimeFiscalLoyers: "micro" },
      { description: "C", loyerAnnuel: "10000", regimeFiscalLoyers: "reel", chargesDeductibles: "4000" },
    ]);
    expect(a.regime).toBe("micro_foncier");
    expect(b).toMatchObject({ categorie: BIC, regime: "micro_bic" });
    expect(c).toMatchObject({ regime: "reel", abattement: "frais_reels", frais_reels: "4000" });
  });

  it("un bien locatif donne sa ligne foncière, et bascule au réel au-delà du seuil", () => {
    expect(lignesDerivees([{ description: "Studio", loyerMensuel: "800" }])[0])
      .toMatchObject({ categorie: FONCIERS, montant_brut: "9600", regime: "micro_foncier" });
    expect(lignesDerivees([{ description: "Immeuble", loyerMensuel: "2000" }])[0].regime)
      .toBe("reel");
    // Un bien sans loyer n'est pas un revenu.
    expect(lignesDerivees([{ description: "Résidence", loyerMensuel: "" }])).toEqual([]);
  });

  it("une ligne saisie d'avant qui reprenait une société reste, comptée", () => {
    const saisie: LigneRevenu = {
      id: "m1", remplace: "societe:s1:remuneration", titulaire: "personne1",
      categorie: BIC, regime: "micro_bic", sous_type: "service", montant_brut: "80 000",
    };
    const lignes = lignesDuBilan([saisie], []);
    expect(lignes.map((l) => l.id)).toEqual(["m1"]);
    expect(synthese(lignes, P).foyer.brut).toBe(80000);
  });

  it("une ligne d'avant qui remplaçait un loyer l'éteint toujours", () => {
    const saisie: LigneRevenu = { id: "m2", remplace: "bien:0:loyer", titulaire: "foyer", categorie: FONCIERS, montant_brut: "8 000" };
    const lignes = lignesDuBilan([saisie], [{ description: "Studio", loyerAnnuel: "9000" }]);
    expect(lignes.map((l) => l.id)).toEqual(["m2"]);
  });

  it("un doublon d'un loyer saisi à la main est signalé, pas supprimé", () => {
    const saisie: LigneRevenu = { id: "d1", titulaire: "foyer", categorie: FONCIERS, montant_brut: "9 000" };
    const lignes = lignesDuBilan([saisie], [{ description: "Studio", loyerAnnuel: "9000" }]);
    expect(doublons(lignes).map((d) => d.ligneId)).toEqual(["d1"]);
    // Les deux comptent : l'écran alerte, il ne décide pas.
    expect(synthese(lignes, P).parCategorie[FONCIERS].brut).toBe(18000);
  });
});

describe("l'étiquette s'ouvre vierge", () => {
  it("rien ne se projette : seules les lignes saisies et les loyers comptent", () => {
    const saisie: LigneRevenu = {
      id: "l1", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES, montant_brut: "62 000",
    };
    const lignes = lignesDuBilan([saisie], []);
    expect(lignes).toHaveLength(1);
    expect(lignes.some((l) => l.origine === "historique")).toBe(false);
    expect(synthese(lignes, P).foyer.brut).toBe(62000);
  });
});

describe("Les totaux que le reste du bilan vient lire", () => {
  it("par catégorie, par titulaire, et le net récurrent", () => {
    const lignes: LigneRevenu[] = [
      { id: "a", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES,
        montant_brut: "60 000", montant_net: "46 000" },
      { id: "b", titulaire: "foyer", categorie: FONCIERS, regime: "micro_foncier",
        montant_brut: "12 000", montant_net: "12 000" },
      { id: "c", titulaire: "personne1", categorie: PLUS_VALUES,
        montant_brut: "200 000", montant_net: "200 000" },
    ];
    const s = synthese(lignes, P);
    expect(s.foyer.net).toBe(258000);
    // On ne prête pas sur une plus-value, et on ne bâtit pas une capacité
    // d'épargne dessus.
    expect(s.netRecurrent).toBe(58000);
    expect(s.netLocatif).toBe(12000);
    expect(s.brutLocatif).toBe(12000);
    expect(s.parTitulaire.personne1.brut).toBe(260000);
  });

  it("les loyers bruts se lisent à part du net, pour la base de l'endettement", () => {
    const lignes: LigneRevenu[] = [
      { id: "a", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES, montant_brut: "", montant_net: "36 000" },
      { id: "b", titulaire: "foyer", categorie: FONCIERS, regime: "micro_foncier", montant_brut: "12 000" },
      // Une ligne qui n'a que son net le porte comme loyer.
      { id: "c", titulaire: "foyer", categorie: FONCIERS, regime: "micro_foncier", montant_brut: "", montant_net: "6 000" },
      // Une plus-value n'est ni récurrente ni locative.
      { id: "d", titulaire: "foyer", categorie: PLUS_VALUES, montant_brut: "50 000" },
    ];
    const s = synthese(lignes, P);
    /* Le foncier au seul brut (« b », fiche d'avant) ne compte nulle part,
       ses loyers non plus. */
    expect(s.brutLocatif).toBe(6000);
    expect(s.netLocatif).toBe(6000);
  });

  it("un net non saisi est estimé depuis le brut, et le dit", () => {
    /** ESTIMÉ AU TAUX DE LA CATÉGORIE, jamais recopié du brut (sinon
     *  « 45 000 bruts » donnerait un net perçu identique). Un salaire brut lu
     *  comme un net gonfle le revenu du ménage de près d'un quart.
     *
     *  L'IMPOSABLE suit le net :
     *  l'abattement de 10 % porte sur le net imposable, jamais sur le brut. */
    const [detail] = synthese(
      [{ id: "a", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES, montant_brut: "60 000" }],
      P,
    ).details;
    /* Ce net ne compte pas (0, un tiret) ; l'imposable estimé, jamais
       imprimé, garde sa base. */
    expect([detail.net, detail.netEstime]).toEqual([0, true]);
    expect([Math.round(detail.imposable), detail.imposableEstime]).toEqual([42120, true]);
    expect(netEstimeDepuisBrut(60000, TRAITEMENTS_SALAIRES, P)).toBeCloseTo(46800, 2);
  });

  it("un bilan vide ne casse pas", () => {
    expect(synthese([], P).foyer).toEqual({ brut: 0, net: 0, imposable: 0 });
  });
});

/* Pas d'impôt estimé à 1 part dans la synthèse ; aucun écran ne le
   lirait, et un impôt recalculé risque d'être faux devant le client. */
describe("la synthèse des revenus ne recalcule plus d'impôt", () => {
  it("donne l'imposable du foyer, sans impôt estimé", () => {
    const s = synthese(
      [{ id: "a", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES, montant_brut: "90 000" }],
      P,
    );
    // Abattement de 10 % sur le net estimé après cotisations.
    expect(s.foyer.imposable).toBeCloseTo(90000 * 0.78 * 0.9, 2);
    expect(Object.keys(s).some((cle) => /impot/i.test(cle))).toBe(false);
  });
});

describe("Du brut au net, quand le net n'est pas déclaré", () => {
  /** Le net non saisi ne se recopie pas du brut : 45 000 bruts annuels en
   *  traitements et salaires ne donnent pas un net perçu identique. Un
   *  salaire brut lu comme un net gonfle le revenu du ménage de près d'un
   *  quart, et avec lui la capacité d'épargne et le taux d'endettement.
   *
   *  Ce net estimé ne compte pas comme revenu
   *  (`net` à 0, marqué estimé) ; il reste la base de l'imposable estimé, et
   *  ses taux se lisent sur `netEstimeDepuisBrut`. */

  it("un SALAIRE brut laisse son net de cotisations", () => {
    const [detail] = synthese(
      [{ id: "a", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES, montant_brut: "45000" }],
      P,
    ).details;

    expect(detail.brut).toBe(45000);
    expect(netEstimeDepuisBrut(45000, TRAITEMENTS_SALAIRES, P)).toBeCloseTo(35100, 0);
    expect([detail.net, detail.netEstime]).toEqual([0, true]);
  });

  it("le net DÉCLARÉ fait toujours foi", () => {
    /** L'estimation ne sert qu'à ne pas mentir en attendant : dès que le
     *  conseiller saisit le vrai net, elle s'efface. */
    const [detail] = synthese(
      [{
        id: "a", titulaire: "personne1", categorie: TRAITEMENTS_SALAIRES,
        montant_brut: "45000", montant_net: "34200",
      }],
      P,
    ).details;

    expect(detail.net).toBe(34200);
    expect(detail.netEstime).toBe(false);
  });

  it("une PENSION a son propre taux, un revenu FONCIER aucun", () => {
    expect(netEstimeDepuisBrut(45000, "pensions_retraites", P)).toBeCloseTo(40905, 0);
    expect(netEstimeDepuisBrut(45000, FONCIERS, P)).toBe(45000);
  });

  it("un revenu de TNS reste à net = brut, et c'est délibéré", () => {
    /** Les cotisations d'un BNC varient du simple au double selon le statut
     *  et la caisse, et le « brut » qu'un client annonce est souvent DÉJÀ
     *  net de charges. Un taux unique y produirait un second chiffre faux,
     *  moins visible que l'égalité. */
    const [detail] = synthese(
      [{ id: "a", titulaire: "personne1", categorie: BNC, montant_brut: "45000" }],
      P,
    ).details;

    expect(netEstimeDepuisBrut(45000, BNC, P)).toBe(45000);
    expect([detail.net, detail.netEstime]).toEqual([0, true]);
  });
});
