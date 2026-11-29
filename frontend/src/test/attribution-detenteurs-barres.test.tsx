/**
 * Corrections des écarts relevés sur les calculs, blocs E et F. Cas chiffrés refaits à la
 * main, reportés en commentaire (avant / après).
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { BlocRevenus } from "@/components/crm/BlocRevenus";
import { MoyensInvestissement } from "@/components/crm/MoyensInvestissement";
import type { Credit } from "@/lib/bilan-credits";
import type { LigneRevenu, ReferentielBilan } from "@/lib/bilan-revenus";
import { montantEnNombre } from "@/lib/formats";
import { capaciteDuFoyer, enveloppeDuFoyer } from "@/lib/moyens-investissement";
import {
  CLE_COMMUN, contributionsDuPatrimoineNet, detenteurDeLaListe, partsDesDetenteurs,
  type EntreePatrimoineNet, type ResolutionDetenteurs,
} from "@/lib/patrimoine-par-detenteur";
import {
  arrondisQuiSomment, CLE_NON_ATTRIBUE, detenteursDuFoyer, repartitionParPersonne,
} from "@/lib/repartition-par-personne";

const texte = (noeud: Element | null) => (noeud?.textContent ?? "").replace(/[\u202f\xa0]/g, " ");

/* Un foyer nommé : Romy (personne:p1) et Jean (personne:p2). `cibleDe` imite
   `cibleAttribution` : une position d'avant se résout, et une valeur inconnue
   se lit comme une civilité, donc « Madame » (le piège que la résolution des
   détenteurs doit éviter). */
const NOMME: ResolutionDetenteurs = {
  personnes: ["personne:p1", "personne:p2"],
  cibleDe: (a) => {
    if (!a || a === "Commun") return "Commun";
    if (a.startsWith("enfant:")) return a;
    if (a === "personne1" || a === "personne:p1") return "personne:p1";
    if (a === "personne2" || a === "personne:p2") return "personne:p2";
    if (a.startsWith("personne:")) return null;
    return "personne:p2";
  },
  cleDePosition: (p) => (p === "personne1" ? "personne:p1" : "personne:p2"),
};
const vide: EntreePatrimoineNet = { biens: [], placements: [], liquidites: [], societes: [], titres: [], credits: [] };
const credit = (c: Partial<Credit>): Credit => ({ id: crypto.randomUUID(), type: "consommation", titulaire: "foyer", ...c });
const repartir = (entree: EntreePatrimoineNet, totalAffiche?: number) => repartitionParPersonne(detenteursDuFoyer({
  personnes: [{ cle: "personne:p1", libelle: "Romy" }, { cle: "personne:p2", libelle: "Jean" }],
  commun: { cle: CLE_COMMUN, libelle: "Commun" }, couple: true,
}), contributionsDuPatrimoineNet(entree, NOMME, montantEnNombre), "Non attribué", totalAffiche);
const lignes = (entree: EntreePatrimoineNet) => repartir(entree).lignes.map((l) => [l.libelle, l.montant, l.pourcentage]);
const P1 = "personne:p1";
const P2 = "personne:p2";

describe("un bien de couple suit le détenteur de sa ligne", () => {
  /* Maison 400 000, prêt rattaché 150 000, parts 50 / 50 saisies.
     Avant : Romy 125 000, Jean 125 000, Commun 0.
     Après, en communauté : Commun 400 000 - 150 000 = 250 000 (100 %). */
  it("communauté avec parts 50 / 50 : tout au Commun, prêt compris", () => {
    expect(lignes({
      ...vide,
      biens: [{ valeur: "400000", attribution: "Commun", modeDetention: "communaute",
        detenteurs: [{ ref: P1, part: "50" }, { ref: P2, part: "50" }] }],
      credits: [credit({ type: "immo_rp", bien_id: "bien:0", capital_restant_du: "150000" })],
    })).toEqual([["Romy", 0, 0], ["Jean", 0, 0], ["Commun", 250_000, 100]]);
  });

  /* Indivision 70 / 30 (séparation de biens) : 400 000 - 150 000.
     Romy 280 000 - 105 000 = 175 000 (70 %) ; Jean 120 000 - 45 000 = 75 000 (30 %). */
  it("indivision 70 / 30 : selon les parts, prêt compris", () => {
    expect(lignes({
      ...vide,
      biens: [{ valeur: "400000", attribution: "Commun", modeDetention: "indivision",
        detenteurs: [{ ref: P1, part: "70" }, { ref: P2, part: "30" }] }],
      credits: [credit({ type: "immo_rp", bien_id: "bien:0", capital_restant_du: "150000" })],
    })).toEqual([["Romy", 175_000, 70], ["Jean", 75_000, 30], ["Commun", 0, 0]]);
  });

  it("la ligne et les barres lisent la même règle : communauté = Commun, indivision = parts", () => {
    const communaute = { modeDetention: "communaute", detenteurs: [{ ref: P1, part: "50" }, { ref: P2, part: "50" }] };
    expect(detenteurDeLaListe(communaute, NOMME)).toBe(CLE_COMMUN);
    expect(partsDesDetenteurs(communaute, NOMME, montantEnNombre)).toBeNull();
    expect(partsDesDetenteurs({ ...communaute, modeDetention: "indivision" }, NOMME, montantEnNombre))
      .toEqual([{ cle: P1, part: 0.5 }, { cle: P2, part: 0.5 }]);
    // Sans mode dit (fiche d'avant), des parts saisies partagent, comme avant.
    expect(partsDesDetenteurs({ detenteurs: communaute.detenteurs }, NOMME, montantEnNombre)).not.toBeNull();
  });

  it("communauté sans liste : l'attribution du bien ; une seule personne listée : elle", () => {
    expect(lignes({ ...vide, biens: [{ valeur: "100000", attribution: P2, modeDetention: "communaute" }] }))
      .toEqual([["Romy", 0, 0], ["Jean", 100_000, 100], ["Commun", 0, 0]]);
    expect(lignes({ ...vide, biens: [{ valeur: "100000", attribution: "Commun", modeDetention: "communaute",
      detenteurs: [{ ref: P1, part: "100" }] }] }))
      .toEqual([["Romy", 100_000, 100], ["Jean", 0, 0], ["Commun", 0, 0]]);
  });

  it("un droit démembré saisi, même sans le mode : ni commun ni partage, l'attribution", () => {
    expect(lignes({ ...vide, biens: [{ valeur: "100000", attribution: P2,
      detenteurs: [{ ref: P1, part: "100", droit: "usufruit" }, { ref: P2, part: "100", droit: "nue_propriete" }] }] }))
      .toEqual([["Romy", 0, 0], ["Jean", 100_000, 100], ["Commun", 0, 0]]);
  });
});

describe("des parts saisies sous les positions d'avant (`personne1`) d'un foyer nommé", () => {
  /* Avant : Commun 400 000 (les refs `personne1` n'étaient pas des clés du foyer).
     Après : Romy 280 000 (70 %), Jean 120 000 (30 %). */
  it("se résolvent comme une attribution et partagent le bien", () => {
    expect(lignes({ ...vide, biens: [{ valeur: "400000", attribution: "Commun", modeDetention: "indivision",
      detenteurs: [{ ref: "personne1", part: "70" }, { ref: "personne2", part: "30" }] }] }))
      .toEqual([["Romy", 280_000, 70], ["Jean", 120_000, 30], ["Commun", 0, 0]]);
  });

  it("une saisie libre ou une société ne se lit jamais « Madame » : pas de partage, l'attribution", () => {
    for (const ref of ["libre", "societe:s1", "", "personne:inconnu"]) {
      expect(lignes({ ...vide, biens: [{ valeur: "400000", attribution: "Commun",
        detenteurs: [{ ref: "personne1", part: "50" }, { ref, part: "50" }] }] }))
        .toEqual([["Romy", 0, 0], ["Jean", 0, 0], ["Commun", 400_000, 100]]);
    }
  });
});

describe("un bien détenu via une SCI va au détenteur de la SCI", () => {
  const SCI = { id: "s1", montant: 200_000, attribution: P2 };
  /* SCI détenue par Jean (quote-part 200 000) ; le bien de la SCI 500 000,
     attribution par défaut Romy, prêt rattaché 100 000.
     Avant : Romy 500 000 - 100 000 = 400 000, Jean 200 000.
     Après : Jean 200 000 + 500 000 - 100 000 = 600 000 (100 %), Romy 0. */
  it("la SCI choisie : son détenteur, prêt rattaché compris", () => {
    expect(lignes({
      ...vide,
      biens: [{ valeur: "500000", attribution: P1, modeDetention: "sci", sciDetentrice: "societe:s1" }],
      societes: [SCI],
      credits: [credit({ type: "immo_locatif", bien_id: "bien:0", capital_restant_du: "100000" })],
    })).toEqual([["Romy", 0, 0], ["Jean", 600_000, 100], ["Commun", 0, 0]]);
  });

  /* Les associés listés avec leurs parts 60 / 40 : 300 000 / 200 000, plus la SCI de Jean. */
  it("ses parts si la liste en porte", () => {
    expect(lignes({
      ...vide,
      biens: [{ valeur: "500000", attribution: P1, modeDetention: "sci", sciDetentrice: "societe:s1",
        detenteurs: [{ ref: P1, part: "60" }, { ref: P2, part: "40" }] }],
      societes: [SCI],
    })).toEqual([["Romy", 300_000, 43], ["Jean", 400_000, 57], ["Commun", 0, 0]]);
  });

  /* Jamais « Non attribué » : SCI pas encore choisie
     ou retirée, le bien se lit comme sa ligne : son attribution, Romy 500 000, et
     le prêt la suit : Romy 400 000, Jean 200 000 (la SCI). Net 600 000. */
  it("une SCI pas encore choisie : l'attribution du bien, comme sa ligne, jamais « Non attribué »", () => {
    for (const sciDetentrice of [undefined, "", "societe:disparue"]) {
      const r = repartir({
        ...vide,
        biens: [{ valeur: "500000", attribution: P1, modeDetention: "sci", sciDetentrice }],
        societes: [SCI],
        credits: [credit({ type: "immo_locatif", bien_id: "bien:0", capital_restant_du: "100000" })],
      });
      expect(r.lignes.map((l) => [l.cle, l.montant])).toEqual([
        [P1, 400_000], [P2, 200_000], [CLE_COMMUN, 0],
      ]);
      expect(r.lignes.some((l) => l.cle === CLE_NON_ATTRIBUE)).toBe(false);
      expect(r.total).toBe(600_000);
    }
  });

  it("une SCI au détenteur introuvable : « Non attribué » ; en commun : Commun", () => {
    const bien = { valeur: "500000", attribution: P1, modeDetention: "sci", sciDetentrice: "societe:s1" };
    expect(repartir({ ...vide, biens: [bien], societes: [{ id: "s1", montant: 0, attribution: "personne:partie" }] })
      .lignes.at(-1)).toMatchObject({ cle: CLE_NON_ATTRIBUE, montant: 500_000 });
    expect(lignes({ ...vide, biens: [bien], societes: [{ id: "s1", montant: 0, attribution: "Commun" }] }))
      .toEqual([["Romy", 0, 0], ["Jean", 0, 0], ["Commun", 500_000, 100]]);
  });
});

describe("la somme des barres est le total affiché", () => {
  it("le plus fort reste vise le total affiché à un euro près, jamais plus", () => {
    // 10,5 + 20,5 = 31 ; affiché 30,4 -> 30 : les parties entières 10 + 20.
    expect(arrondisQuiSomment([10.5, 20.5], 30.4)).toEqual([10, 20]);
    // Affiché 31,6 -> 32 (2 de plus que 30) : écart d'un euro sur 31, accepté.
    expect(arrondisQuiSomment([10.5, 20.5], 31.6)).toEqual([11, 21]);
    // Sous les parties entières : l'euro se retire au plus petit reste (10 + 20 -> 10 + 19).
    expect(arrondisQuiSomment([10, 20], 29.4)).toEqual([10, 19]);
    // Négatifs : -2,5 affiché -2,49999 -> -2.
    expect(arrondisQuiSomment([-2.5], -2.4999999)).toEqual([-2]);
    // Plus d'un euro d'écart : un calcul différent, pas un arrondi ; les lignes gardent leur somme.
    expect(arrondisQuiSomment([10, 20], 35)).toEqual([10, 20]);
    expect(arrondisQuiSomment([10, 20], Number.NaN)).toEqual([10, 20]);
    expect(arrondisQuiSomment([10, 20])).toEqual([10, 20]);
  });

  /* Paul 48 292,02 + 3 249,86, Marie 84 112,69, dividendes du foyer 999,93.
     Net exact 136 654,50 : l'en-tête l'additionne ligne à ligne (136 654,49999999997,
     « 136 654 € »), les barres par personne (136 654,5 -> 136 655 sans la cible).
     Après (plus fort reste, cible 136 654) : parties entières 51 541 + 84 112 + 999 =
     136 652, les 2 € aux plus forts restes (0,93 du foyer, 0,88 de Paul) :
     51 542 + 84 112 + 1 000 = 136 654. % : 37,72 / 61,55 / 0,73 -> 37 / 61 / 0,
     reste 2 : Commun (0,73) et Paul (0,72) -> 38 / 61 / 1. */
  it("à 50 centimes, la somme des barres est l'en-tête à l'euro", () => {
    const dividendes = (id: string, titulaire: LigneRevenu["titulaire"], net: string): LigneRevenu => ({
      id, titulaire, categorie: "rcm_dividendes", libelle: "Dividendes", montant_brut: "", montant_net: net,
    });
    render(
      <BlocRevenus
        lignes={[
          dividendes("a", "personne1", "48292,02"), dividendes("b", "personne2", "84112,69"),
          dividendes("c", "personne1", "3249,86"), dividendes("d", "foyer", "999,93"),
        ]}
        biens={[]} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()}
      />,
    );
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("136 654 €/an");
    const montants = within(screen.getByTestId("repartition-par-personne")).getAllByTestId("ligne-barre").map(texte);
    expect(montants).toEqual(["Paul LEFORT38 %51 542 €/an", "Marie LEFORT61 %84 112 €/an", "Commun1 %1 000 €/an"]);
  });
});

const REFERENTIEL = {
  revenus: {
    categories: [
      { code: "traitements_salaires", libelle: "Traitements et salaires", regimes: [],
        sous_types: [], abattements: ["forfaitaire"], locative: false, recurrente: true },
      { code: "rcm_dividendes", libelle: "Dividendes", regimes: [{ code: "pfu", libelle: "Prélèvement forfaitaire unique" }],
        sous_types: [], abattements: ["micro"], locative: false, recurrente: true },
    ],
    titulaires: ["personne1", "personne2", "foyer"],
    periodicites: [{ code: "annuelle", libelle: "Annuelle", occurrences: 1 }],
  },
  parametres: {
    millesime: 2026,
    precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
    endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
    retraite: {},
    revenus: {
      traitements_salaires: { abattement_pct: 10, plancher_euros: 504, plafond_euros: 14426 },
      micro_foncier: { abattement_pct: 30 },
    },
  },
  hypotheses: [],
} as unknown as ReferentielBilan;
const PERSONNES = [
  { cle: "personne1" as const, libelle: "Paul LEFORT" },
  { cle: "personne2" as const, libelle: "Marie LEFORT" },
];

describe("le commun d'une personne seule suit la règle du patrimoine par détenteur", () => {
  const seul = (communDuFoyer?: boolean) => render(
    <BlocRevenus
      lignes={[{ id: "a", titulaire: "personne1", categorie: "traitements_salaires", libelle: "Salaire", montant_brut: "", montant_net: "45000" }]}
      biens={[{ type: "Investissement locatif", loyerAnnuel: "10000", regimeFiscalLoyers: "micro", attribution: "foyer" }] as never}
      personnes={[PERSONNES[0]]} referentiel={REFERENTIEL} onChange={vi.fn()} communDuFoyer={communDuFoyer}
    />,
  );

  /* Non mariée : 45 000 + 10 000 = 55 000, une seule ligne : pas de barres. */
  it("non mariée : pas de ligne « Commun », le total reste 55 000", () => {
    seul(false);
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("55 000 €/an");
    expect(screen.queryByTestId("repartition-par-personne")).toBeNull();
  });

  /* Mariée (conjoint hors fiche) : Paul 45 000 (82 %), Commun 10 000 (18 %). */
  it("mariée : la ligne « Commun » reste, comme au patrimoine", () => {
    seul(true);
    expect(within(screen.getByTestId("repartition-par-personne")).getAllByTestId("ligne-barre").map(texte))
      .toEqual(["Paul LEFORT82 %45 000 €/an", "Commun18 %10 000 €/an"]);
  });
});

describe("la capacité d'épargne n'est jamais négative", () => {
  it("un négatif d'avant se lit comme une case vide, au calcul", () => {
    expect(capaciteDuFoyer({ effortEpargneMensuelPersonne1: "-500" }, montantEnNombre).total).toBeNull();
    expect(capaciteDuFoyer({ effortEpargneMensuelPersonne1: "-500", effortEpargneMensuelPersonne2: "200" }, montantEnNombre).total).toBe(200);
    expect(capaciteDuFoyer({ effortEpargneMensuelPersonne1: "300", effortEpargneMensuelFoyer: "-1000" }, montantEnNombre))
      .toEqual({ addition: 300, manuel: null, total: 300, ancienne: null });
    expect(capaciteDuFoyer({ effortEpargneMensuel: "-100" }, montantEnNombre).ancienne).toBeNull();
    expect(enveloppeDuFoyer({ epargneDisponibleInvestir: "-50000" }, montantEnNombre).total).toBeNull();
    expect(Object.is(capaciteDuFoyer({ effortEpargneMensuelFoyer: "-0" }, montantEnNombre).total, 0)).toBe(true);
  });

  const monter = (fiche: Record<string, unknown>, poser = vi.fn()) => {
    render(
      <MoyensInvestissement
        fiche={fiche} poser={poser} patrimoineFinancier={100_000}
        personnes={[{ position: "personne1", libelle: "Pierre" }, { position: "personne2", libelle: "Gisèle" }]}
      />,
    );
    return poser;
  };

  it("la saisie refuse le signe moins, comme l'enveloppe", () => {
    const poser = monter({});
    fireEvent.change(screen.getByLabelText("Capacité d'épargne mensuelle - Pierre"), { target: { value: "-500" } });
    expect(poser).toHaveBeenLastCalledWith("effortEpargneMensuelPersonne1", "500");
    fireEvent.change(screen.getByLabelText("Capacité d'épargne mensuelle - Total foyer"), { target: { value: "-800" } });
    expect(poser).toHaveBeenLastCalledWith("effortEpargneMensuelFoyer", "800");
  });

  it("un négatif déjà en base s'affiche vide ; le total est Madame seule", () => {
    monter({ effortEpargneMensuelPersonne1: "-500", effortEpargneMensuelPersonne2: "200" });
    expect(screen.getByLabelText<HTMLInputElement>("Capacité d'épargne mensuelle - Pierre").value).toBe("");
    expect(screen.getByLabelText<HTMLInputElement>("Capacité d'épargne mensuelle - Total foyer").placeholder).toBe("200");
    expect(screen.getByTestId("total-calcule")).toBeTruthy();
  });
});
