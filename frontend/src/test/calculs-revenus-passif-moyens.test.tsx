/**
 * Contrôle des calculs, blocs E et F : barres des revenus, passif ligne à
 * ligne, moyens d'investissement. Valeurs attendues calculées hors du code
 * testé, reportées en commentaire.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";

import { BlocRevenus } from "@/components/crm/BlocRevenus";
import { passifDuBilan, type Credit } from "@/lib/bilan-credits";
import type { LigneRevenu, ReferentielBilan } from "@/lib/bilan-revenus";
import { patrimoineFinancier } from "@/lib/bilan-patrimoine";
import { euros, montantEnNombre } from "@/lib/formats";
import { capaciteDuFoyer, enveloppeDuFoyer } from "@/lib/moyens-investissement";
import { partDuPatrimoineFinancier } from "@/lib/objectifs-r1";
import { contributionsDuPatrimoineNet, type EntreePatrimoineNet } from "@/lib/patrimoine-par-detenteur";
import { detenteursDuFoyer, repartitionParPersonne } from "@/lib/repartition-par-personne";

const texte = (noeud: Element | null) => (noeud?.textContent ?? "").replace(/[\u202f\xa0]/g, " ");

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
const salaire = (id: string, titulaire: LigneRevenu["titulaire"], net: string): LigneRevenu => ({
  id, titulaire, categorie: "traitements_salaires", libelle: "Salaire", montant_brut: "", montant_net: net,
});

describe("la somme des barres est le total de l'en-tête (loyers au brut)", () => {
  /* Paul 45 000 de salaire + 70 % d'un loyer brut de 10 001 (bloc G : brut, au
     centime au plus fort reste : 7 000,70) = 52 000,70 ; Marie 33 000 + 3 000,30 =
     36 000,30 ; Commun : dividendes 2 000,50 et le loyer d'un bien d'enfant
     (titulaire « foyer ») 5 000 = 7 000,50.
     Total 95 001,50 -> 95 002 €/an. Barres (plus fort reste, cible 95 002) :
     52 000,70 -> 52 001 ; 36 000,30 -> 36 000 ; 7 000,50 -> 7 001.
     % : 54,74 / 37,89 / 7,37 -> 54 / 37 / 7 = 98, reste 2 -> Marie 38, Paul 55. */
  it("couple, loyer 70/30, commun, bien d'enfant : au commun ; la somme est l'en-tête à l'euro", () => {
    render(
      <BlocRevenus
        lignes={[
          salaire("a", "personne1", "45000"), salaire("b", "personne2", "33000"),
          { id: "c", titulaire: "foyer", categorie: "rcm_dividendes", libelle: "Dividendes", montant_brut: "", montant_net: "2000,50" },
        ]}
        biens={[
          { type: "Investissement locatif", loyerAnnuel: "10001", regimeFiscalLoyers: "micro", attribution: "foyer",
            repartition: [{ titulaire: "personne1", part: 70 }, { titulaire: "personne2", part: 30 }] },
          { type: "Investissement locatif", description: "Studio de Wilfrid", loyerAnnuel: "5000", regimeFiscalLoyers: "micro", attribution: "enfant:e1" },
        ] as never}
        personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()}
      />,
    );
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("95 002 €/an");
    expect(within(screen.getByTestId("repartition-par-personne")).getAllByTestId("ligne-barre").map(texte)).toEqual([
      "Paul LEFORT55 %52 001 €/an", "Marie LEFORT38 %36 000 €/an", "Commun7 %7 001 €/an",
    ]);
  });

  /* Personne seule NON mariée : le « commun » revient à la personne (rien n'y
     est « en commun ») ; le bloc revenus affiche une ligne « Commun » pour un loyer
     d'un bien sans détenteur. Paul 45 000 + loyer 10 000 (titulaire « foyer »). */
  it("une personne seule non mariée n'a pas de ligne « Commun » dans ses revenus", () => {
    render(
      <BlocRevenus
        lignes={[salaire("a", "personne1", "45000")]}
        biens={[{ type: "Investissement locatif", loyerAnnuel: "10000", regimeFiscalLoyers: "micro", attribution: "foyer" }] as never}
        personnes={[PERSONNES[0]]} referentiel={REFERENTIEL} onChange={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("repartition-par-personne")).toBeNull();
  });
});

const RESOLUTION = {
  personnes: ["personne1", "personne2"],
  cibleDe: (a: string | undefined) => (!a || a === "Commun" ? "Commun" : a.startsWith("enfant:") || a === "personne1" || a === "personne2" ? a : null),
  cleDePosition: (p: "personne1" | "personne2") => p,
};
const vide: EntreePatrimoineNet = { biens: [], placements: [], liquidites: [], societes: [], titres: [], credits: [] };
const repartir = (entree: EntreePatrimoineNet, totalAffiche?: number) => repartitionParPersonne(detenteursDuFoyer({
  personnes: [{ cle: "personne1", libelle: "Pierre" }, { cle: "personne2", libelle: "Gisèle" }],
  commun: { cle: "Commun", libelle: "Commun" }, couple: true,
}), contributionsDuPatrimoineNet(entree, RESOLUTION, montantEnNombre), "Non attribué", totalAffiche);
const lignes = (entree: EntreePatrimoineNet) => repartir(entree).lignes.map((l) => [l.libelle, l.montant, l.pourcentage]);
/** Le net de l'écran (`FicheClient` : immobilier + financier + sociétés - passif). */
const netEcran = (e: EntreePatrimoineNet) => e.biens.reduce((s, b) => s + montantEnNombre(b.valeur), 0)
  + patrimoineFinancier(e.placements as never[], 0, montantEnNombre) - passifDuBilan(e.credits, e.biens);

describe("le passif ligne à ligne", () => {
  /* Maison 400 000 à 70/30 ; un prêt rattaché qui ne sait pas dire son capital
     restant dû (ni CRD ni date de déblocage) : 0 au passif, la case d'avant du
     bien (50 000) compte, et suit le bien : -35 000 / -15 000.
     Un prêt rattaché à un bien supprimé (bien:9), au nom de Gisèle : 10 000.
     Pierre 280 000 - 35 000 = 245 000 ; Gisèle 120 000 - 15 000 - 10 000 = 95 000.
     Net 400 000 - 60 000 = 340 000 ; % 72,06 / 27,94 -> 72 / 28. */
  it("prêt sans capital connu : la case du bien compte et suit ses parts ; prêt d'un bien disparu : son titulaire", () => {
    const entree: EntreePatrimoineNet = {
      ...vide,
      biens: [{ valeur: "400000", creditRestant: "50000", attribution: "Commun",
        detenteurs: [{ ref: "personne1", part: "70" }, { ref: "personne2", part: "30" }] }],
      credits: [
        { id: "c1", type: "immo_rp", bien_id: "bien:0", titulaire: "foyer", capital_initial: "300000" } as Credit,
        { id: "c2", type: "immo_locatif", bien_id: "bien:9", titulaire: "personne2", capital_restant_du: "10000" } as Credit,
      ],
    };
    expect(lignes(entree)).toEqual([["Pierre", 245_000, 72], ["Gisèle", 95_000, 28], ["Commun", 0, 0]]);
    expect(repartir(entree).total).toBe(netEcran(entree));
  });

  /* Le net exact est 164 011,50 € : l'écran l'additionne par catégorie
     (164 011,49999999997 en flottants, « 164 011 € »), les barres par détenteur
     (164 011,5 -> 164 012 €). E1 : l'écran passe le net qu'il affiche ; les
     lignes somment son arrondi. */
  it("à 50 centimes près, la somme des barres suit l'arrondi du net affiché", () => {
    const entree: EntreePatrimoineNet = {
      ...vide,
      biens: [{ valeur: "85826,54", attribution: "Commun" }],
      placements: [{ encours: "36852,53", attribution: "personne2" }, { encours: "91423,97", attribution: "personne2" }],
      credits: [{ id: "c0", type: "consommation", titulaire: "personne2", capital_restant_du: "50091,54" } as Credit],
    };
    expect(euros(repartir(entree, netEcran(entree)).total)).toBe(euros(netEcran(entree)));
    expect(euros(repartir(entree).total)).not.toBe(euros(netEcran(entree)));
  });
});

const lu = montantEnNombre;
describe("le Total foyer effectif", () => {
  it("vide partout : null (pas de 0 fabriqué) ; « 0 » saisi est une réponse", () => {
    expect(capaciteDuFoyer({}, lu).total).toBeNull();
    expect(enveloppeDuFoyer({}, lu).total).toBeNull();
    expect(capaciteDuFoyer({ effortEpargneMensuelPersonne1: "0" }, lu).total).toBe(0);
  });

  /* 300,30 + 200,45 = 500,75 (pas 500,74999...) ; la case commune d'avant 800 s'ajoute :
     1 300,75 ; une saisie manuelle 1 000 prime ; « » la rend à l'addition. */
  it("centimes, case commune d'avant, saisie manuelle qui prime, vidée", () => {
    const fiche = { effortEpargneMensuelPersonne1: "300,30", effortEpargneMensuelPersonne2: "200,45", effortEpargneMensuel: "800" };
    expect(capaciteDuFoyer(fiche, lu).total).toBeCloseTo(1300.75, 9);
    expect(capaciteDuFoyer({ ...fiche, effortEpargneMensuelFoyer: "1 000" }, lu).total).toBe(1000);
    expect(capaciteDuFoyer({ ...fiche, effortEpargneMensuelFoyer: "  " }, lu).total).toBeCloseTo(1300.75, 9);
  });

  /* Une fiche d'avant n'a que la clé du foyer : elle reste le total ; Monsieur
     saisi ensuite (300) ne la remplace pas (la clé du foyer est « manuelle »). */
  it("ancienne fiche : `epargneDisponibleInvestir` seul fait le total, et prime sur une saisie par personne", () => {
    expect(enveloppeDuFoyer({ epargneDisponibleInvestir: "250000" }, lu)).toEqual({ addition: null, manuel: 250000, total: 250000, ancienne: null });
    expect(enveloppeDuFoyer({ epargneDisponibleInvestir: "250000", epargneDisponibleInvestirPersonne1: "300" }, lu).total).toBe(250000);
  });

  /* « soit X % » : 300 000 / 601 000 = 49,92 -> 50 ; 1 / 601 000 -> 0 (l'écran dit « moins de 1 % ») ;
     patrimoine financier nul ou négatif, enveloppe nulle : rien. */
  it("« soit X % » : arrondi, petit montant, patrimoine nul", () => {
    expect(partDuPatrimoineFinancier(300_000, 601_000)).toBe(50);
    expect(partDuPatrimoineFinancier(1, 601_000)).toBe(0);
    expect(partDuPatrimoineFinancier(300_000, 0)).toBeNull();
    expect(partDuPatrimoineFinancier(300_000, -5_000)).toBeNull();
    expect(partDuPatrimoineFinancier(0, 601_000)).toBeNull();
  });
});
