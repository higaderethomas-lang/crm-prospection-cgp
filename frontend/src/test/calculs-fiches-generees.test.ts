/**
 * Contrôle des calculs : 1 200 fiches générées (graine fixe), écran contre
 * serveur contre imprimé. Les écarts trouvés, réduits au cas minimal,
 * restent en garde avec leurs cas extrêmes ; puis un test de propriété à
 * graine fixe sur 50
 * fiches générées (invariants de l'écran seul).
 */
import { describe, expect, it } from "vitest";

import { patrimoineFinancier, loyerAnnuelDuBien } from "@/lib/bilan-patrimoine";
import { lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan } from "@/lib/bilan-revenus";
import { moderniserFiche } from "@/lib/fiche-ancienne";
import { euros, montantEnNombre } from "@/lib/formats";
import { contributionsDuPatrimoineNet, type EntreePatrimoineNet, type ResolutionDetenteurs } from "@/lib/patrimoine-par-detenteur";
import { arrondiAffiche, detenteursDuFoyer, repartitionParPersonne } from "@/lib/repartition-par-personne";

const P = {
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
    micro_ba: { abattement_pct: 87, plancher_euros: 305 },
    dividendes_bareme: { abattement_pct: 40, plancher_euros: 0 },
    prelevements_sociaux_pct: 18.6,
    prelevements_sociaux_derogatoires_pct: 17.2,
    cotisations_salariales_pct: 22,
    prelevements_pensions_pct: 9.1,
    mois_epargne_precaution: 6,
  },
} as unknown as ParametresBilan;

const PERSONNES = ["personne1", "personne2"];
const RESOLUTION: ResolutionDetenteurs = {
  personnes: PERSONNES,
  cibleDe: (a) => (!a || a === "Commun" ? "Commun"
    : a.startsWith("enfant:") || PERSONNES.includes(a) ? a : null),
  cleDePosition: (p) => p,
};
const DETENTEURS = detenteursDuFoyer({
  personnes: [{ cle: "personne1", libelle: "Pierre" }, { cle: "personne2", libelle: "Gisèle" }],
  commun: { cle: "Commun", libelle: "Commun" }, couple: true,
  enfants: { cle: "enfants", libelle: "Enfants" },
});
const vide: EntreePatrimoineNet = { biens: [], placements: [], liquidites: [], societes: [], titres: [], credits: [] };

describe("écarts réels réduits au cas minimal", () => {
  /* E3 : un placement d'un bloc hors des quatre (donnée d'avant, import) ne
     compte pas dans le patrimoine financier (10 000) ; il ne doit pas compter
     non plus dans ses barres ni celles du patrimoine net (sinon 10 000 +
     5 000 = 15 000 sous un total de 10 000). `lib/patrimoine-par-detenteur.ts`
     filtre `BLOCS_FINANCIERS` comme `patrimoineFinancier`. */
  it("la somme des barres du financier est le total, bloc inconnu compris", () => {
    const placements = [
      { bloc: "investie" as const, type: "PEA", encours: "10000", attribution: "personne1" },
      { bloc: "immobilier" as never, type: "PEA", encours: "5000", attribution: "personne2" },
    ];
    const total = patrimoineFinancier(placements, 0, montantEnNombre);
    expect(total).toBe(10000);
    const barres = repartitionParPersonne(DETENTEURS,
      contributionsDuPatrimoineNet({ ...vide, placements }, RESOLUTION, montantEnNombre), "Non attribué", total);
    expect(barres.total).toBe(10000);
  });

  /* E5 : `lib/fiche-ancienne.ts` (`texte`) lit aussi les nombres. Une
     taxe foncière d'avant posée en nombre JSON sur un bien (import) se reprend
     au foyer : l'écran dit 2 976 €, comme le serveur et l'imprimé
     (`bilan_precaution.taxes_foncieres_annuelles`, `depuis_saisie`). */
  it("la taxe foncière d'un bien en nombre se reprend au foyer, comme au serveur", () => {
    const fiche: Record<string, unknown> = moderniserFiche({ biensImmobiliers: [{ type: "Investissement locatif", taxeFonciere: 2976 }] });
    expect(montantEnNombre(String(fiche.taxeFonciere ?? ""))).toBe(2976);
  });

  /* E5, même cause : une précaution souhaitée en nombre (46 519) ne doit pas
     être vue vide, sinon la cible « manuelle » d'avant (23 269) l'écrase à
     l'ouverture et à la première sauvegarde. Le serveur et l'imprimé disent 46 519. */
  it("une précaution souhaitée en nombre n'est pas écrasée par la cible d'avant", () => {
    const fiche = moderniserFiche({ epargnePrecaution: 46519, precautionCibleMode: "manuelle", precautionCibleManuelle: "23269" });
    expect(fiche.epargnePrecaution).toBe(46519);
  });

  /* E7 : un titulaire de revenu hors des trois (`personne:<uuid>`, écrit
     par un PUT ; l'écran n'en écrit pas) compte au foyer, à l'écran comme au
     serveur (`bilan_revenus.py`, `detail_ligne` : titulaire hors TITULAIRES -> foyer). */
  it("un titulaire inconnu compte au foyer, comme au serveur", () => {
    const lignes = [{ id: "r", titulaire: "personne:x" as never, categorie: "traitements_salaires", montant_net: "1000" }];
    expect(synthese(lignes as LigneRevenu[], P).parTitulaire.foyer.net).toBe(1000);
  });
});

describe("corrections, cas extrêmes", () => {
  it("bloc inconnu hors des barres du patrimoine par détenteur (biens compris), découvert déduit, négatif borné", () => {
    const placements = [
      { bloc: "investie" as const, type: "PEA", encours: "10000", attribution: "personne1" },
      { bloc: "immobilier" as never, type: "PEA", encours: "5000", attribution: "personne2" },
      { type: "Compte courant", encours: "-300", attribution: "personne2" },
      { bloc: "alternatifs" as const, type: "Crypto-actifs", encours: "-5000", attribution: "personne1" },
    ];
    const financier = patrimoineFinancier(placements, 0, montantEnNombre);
    expect(financier).toBe(9700);
    const biens = [{ type: "Résidence principale", valeur: "250000", attribution: "Commun" }];
    const barres = repartitionParPersonne(DETENTEURS,
      contributionsDuPatrimoineNet({ ...vide, placements, biens } as never, RESOLUTION, montantEnNombre), "Non attribué", financier + 250000);
    expect(barres.total).toBe(259700);
    expect(barres.lignes.reduce((s, l) => s + (l.pourcentage ?? 0), 0)).toBe(100);
  });

  it("nombres JSON lus (taxe foncière de deux biens, précaution, 0), chaînes inchangées", () => {
    const taxes = moderniserFiche({ biensImmobiliers: [{ taxeFonciere: 1200.5 }, { taxeFonciere: "800" }] }) as Record<string, unknown>;
    expect(taxes.taxeFonciere).toBe("2000.5");
    // Une taxe du foyer en nombre fait foi : les biens ne s'y ajoutent pas.
    const foyer = moderniserFiche({ taxeFonciere: 1500, biensImmobiliers: [{ taxeFonciere: "800" }] }) as Record<string, unknown>;
    expect(foyer.taxeFonciere).toBe(1500);
    // Zéro en nombre est une saisie : la cible d'avant ne l'écrase pas.
    expect(moderniserFiche({ epargnePrecaution: 0, precautionCibleMode: "manuelle", precautionCibleManuelle: "23269" }).epargnePrecaution).toBe(0);
    expect(moderniserFiche({ epargnePrecaution: "", precautionCibleMode: "manuelle", precautionCibleManuelle: 23269 }).epargnePrecaution).toBe("23269");
    // Un identifiant d'enfant en nombre se garde, en texte (`enfant:3` le désigne).
    expect((moderniserFiche({ enfants: [{ id: 3, prenom: "Carole" }] } as Record<string, unknown>).enfants as { id: unknown }[])[0].id).toBe("3");
  });

  it("vide et inconnu au foyer, positions gardées", () => {
    const lignes = [
      { id: "a", titulaire: "" as never, categorie: "traitements_salaires", montant_net: "100" },
      { id: "b", titulaire: "personne:x" as never, categorie: "traitements_salaires", montant_net: "1000" },
      { id: "c", titulaire: "personne2", categorie: "traitements_salaires", montant_net: "50" },
    ] as LigneRevenu[];
    const resume = synthese(lignes, P);
    expect(resume.parTitulaire.foyer.net).toBe(1100);
    expect(resume.parTitulaire.personne2.net).toBe(50);
    expect(Object.keys(resume.parTitulaire).sort()).toEqual(["foyer", "personne1", "personne2"]);
  });

  /* E8 : loyer saisi -37 147 sans régime (base = net), imposable saisi à la main
     -500, intérêts -116 705, BIC au réel -8 000 : chaque ligne à 0, jamais « -0 » ; le salaire de
     30 000 (abattement 10 % : 27 000) reste entier, le total du foyer vaut 27 000. */
  it("une ligne négative ne rend jamais d'imposable négatif, ni la ligne ni le total", () => {
    const lignes = [
      { id: "l", titulaire: "foyer", categorie: "fonciers", montant_net: "-37147" },
      { id: "m", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "10000", montant_imposable: "-500" },
      { id: "i", titulaire: "personne2", categorie: "rcm_interets", montant_net: "-116705" },
      { id: "z", titulaire: "personne2", categorie: "rcm_interets", montant_net: "-0" },
      { id: "s", titulaire: "personne2", categorie: "traitements_salaires", montant_net: "30000" },
      { id: "b", titulaire: "personne1", categorie: "bic", regime: "reel", montant_net: "-8000" },
    ] as LigneRevenu[];
    const resume = synthese(lignes, P);
    const parId = Object.fromEntries(resume.details.map((d) => [d.ligne.id, d.imposable]));
    expect(parId).toEqual({ l: 0, m: 0, i: 0, z: 0, s: 27000, b: 0 });
    for (const d of resume.details) expect(Object.is(d.imposable, -0)).toBe(false);
    expect(resume.foyer.imposable).toBe(27000);
    expect(resume.parTitulaire.personne1.imposable).toBe(0);
  });
});

/* --- Propriété : 50 fiches générées, graine fixe ---------------------------- */

function graine(a: number) {
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const hasard = graine(20261126);
const choix = <T,>(liste: readonly T[]): T => liste[Math.floor(hasard() * liste.length)];
const montant = (max: number): string => {
  const v = hasard() * max;
  return choix([
    () => String(Math.round(v)), () => v.toFixed(2).replace(".", ","),
    () => Math.round(v).toLocaleString("fr-FR"), () => String(Math.floor(100_000_000 + hasard() * 899_999_999)),
    () => `${Math.round(v)},50`, () => "", () => "abc",
  ])();
};
const ATTRIBUTIONS = ["personne1", "personne2", "Commun", "enfant:e0", "personne:parti"];

describe("Propriété (50 fiches, graine 20261126) : barres = total affiché, % = 100, loyers au brut", () => {
  for (let k = 0; k < 50; k += 1) {
    const biens = Array.from({ length: Math.floor(hasard() * 4) }, () => ({
      type: "Investissement locatif", valeur: montant(900_000), attribution: choix(ATTRIBUTIONS),
      ...(hasard() < 0.5 ? { loyerAnnuel: montant(40_000) } : { loyerMensuel: montant(3_000) }),
      regimeFiscalLoyers: choix(["micro", "reel", ""] as const), chargesDeductibles: montant(30_000),
      ...(hasard() < 0.4 ? { modeDetention: "indivision", detenteurs: [
        { nom: "Pierre", part: choix(["50", "70", "60", "33,33"]), ref: "personne1" },
        { nom: "Gisèle", part: choix(["50", "30", "40", "66,67"]), ref: "personne2" }] } : {}),
    }));
    const placements = Array.from({ length: Math.floor(hasard() * 6) }, () => ({
      bloc: choix(["disponibilites", "investie", "retraite", "alternatifs"] as const),
      type: "Autre", encours: montant(300_000), attribution: choix(ATTRIBUTIONS),
    }));
    it(`fiche ${k}`, () => {
      const financier = patrimoineFinancier(placements, 0, montantEnNombre);
      const immo = biens.reduce((s, b) => s + Math.max(montantEnNombre(b.valeur), 0), 0);
      for (const [entree, total] of [
        [{ ...vide, placements }, financier],
        [{ ...vide, placements, biens }, financier + immo],
      ] as const) {
        const barres = repartitionParPersonne(DETENTEURS,
          contributionsDuPatrimoineNet(entree, RESOLUTION, montantEnNombre), "Non attribué", total);
        expect(barres.total).toBe(arrondiAffiche(total));
        if (barres.total > 0) expect(barres.lignes.reduce((s, l) => s + (l.pourcentage ?? 0), 0)).toBe(100);
        expect(euros(total)).not.toMatch(/NaN|Infinity|^-0/);
      }
      const biensRevenus = biens.map((b) => ({ ...b,
        repartition: (b.detenteurs ?? []).map((d) => ({ titulaire: d.ref, part: montantEnNombre(d.part) })) }));
      const resume = synthese(lignesDuBilan([], biensRevenus as never), P, true);
      biens.forEach((b, rang) => {
        const lignes = resume.details.filter((d) => (d.ligne.source ?? "").startsWith(`bien:${rang}:loyer`));
        const brut = loyerAnnuelDuBien(b, montantEnNombre);
        expect(lignes.reduce((s, d) => s + d.net, 0)).toBeCloseTo(Math.max(brut, 0), 2);
        for (const d of lignes) {
          expect(d.imposable).toBeGreaterThanOrEqual(0);
          expect(d.imposable).toBeLessThanOrEqual(d.net + 0.005);
        }
      });
      const barresRevenus = repartitionParPersonne(detenteursDuFoyer({
        personnes: [{ cle: "personne1", libelle: "Pierre" }, { cle: "personne2", libelle: "Gisèle" }],
        commun: { cle: "foyer", libelle: "Commun" }, couple: true,
      }), resume.details.map(({ ligne, net }) => ({ cle: ligne.titulaire || "foyer", montant: net })), "Non attribué", resume.foyer.net);
      expect(barresRevenus.total).toBe(arrondiAffiche(resume.foyer.net));
    });
  }
});
