/**
 * L'écran et le bilan imprimé, sur la même fiche.
 *
 * Mêmes cas, mêmes chiffres que `backend/tests/test_parite_bilan_imprime.py`,
 * dans `test/corpus/cas_reference_bilan.json` (`bilan_ecran_imprime`) : lignes
 * dérivées des biens, total des charges, patrimoine financier, passif,
 * revenus nets du foyer.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { ageDepuis } from "@/lib/age";
import { passifDuBilan, type Credit } from "@/lib/bilan-credits";
import { patrimoineFinancier } from "@/lib/bilan-patrimoine";
import { chargeEmpruntAnnuelle, chargesCourantesAnnuelles, chargesDuFoyer } from "@/lib/bilan-precaution";
import { lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan } from "@/lib/bilan-revenus";
import { montantEnNombre } from "@/lib/formats";
import { attributionEffectiveDuBien } from "@/lib/patrimoine-par-detenteur";

/** Les valeurs par défaut du produit, recopiées du serveur pour les tests seulement. */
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
  },
} as unknown as ParametresBilan;

interface Cas {
  nom: string; au: string; fiche: Record<string, unknown>;
  charges_courantes: number; charge_emprunt: number; patrimoine_financier: number; passif: number;
  net_recurrent: number; net_foyer: number; brut_locatif?: number; lignes_derivees: { source: string; net: number }[];
  /** L'imposable du foyer, et le net par titulaire, facultatifs. */
  imposable_foyer?: number; net_par_titulaire?: Record<string, number>;
  charges_du_foyer: { recurrentes: number; emprunts: number; fiscales: number; total: number };
}

const CAS = (JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
) as { bilan_ecran_imprime: { cas: Cas[] } }).bilan_ecran_imprime.cas;

const auCentime = (valeur: number) => Math.round(valeur * 100) / 100;
const jour = (iso: string) => {
  const [a, m, j] = iso.split("-").map(Number);
  return new Date(a, m - 1, j);
};

describe("L'écran et le bilan imprimé disent le même chiffre", () => {
  it.each(CAS.map((c) => [c.nom, c] as const))("%s", (_n, cas) => {
    const fiche = cas.fiche;
    expect(auCentime(chargesCourantesAnnuelles(fiche))).toBe(cas.charges_courantes);
    expect(auCentime(chargeEmpruntAnnuelle(fiche, P))).toBe(cas.charge_emprunt);
    const charges = chargesDuFoyer(fiche, P);
    expect(Object.fromEntries(Object.entries(charges).map(([cle, v]) => [cle, auCentime(v)]))).toEqual(cas.charges_du_foyer);
    const liquidites = ["liquidites", "liquiditesPersonne1", "liquiditesPersonne2"]
      .reduce((t, cle) => t + montantEnNombre(fiche[cle] as string | undefined), 0);
    const placements = (fiche.placementsFinanciers ?? []) as { bloc?: never; type?: string; encours?: string }[];
    expect(auCentime(patrimoineFinancier(placements, liquidites, montantEnNombre))).toBe(cas.patrimoine_financier);
    const biens = (fiche.biensImmobiliers ?? []) as { creditRestant?: string }[];
    expect(auCentime(passifDuBilan((fiche.credits ?? []) as Credit[], biens, P, jour(cas.au)))).toBe(cas.passif);
    /* Les biens tels que la fiche les passe aux revenus (`biensPourRevenus`) : la
       `repartition` est déjà au corpus ; l'attribution effective, celle de la SCI choisie. */
    const biensDesRevenus = ((fiche.biensImmobiliers ?? []) as { attribution?: string }[]).map((b) => ({
      ...b, attribution: attributionEffectiveDuBien(b, (fiche.societes ?? []) as { id?: string; attribution?: string }[]) ?? b.attribution,
    }));
    const revenus = synthese(lignesDuBilan((fiche.revenus ?? []) as LigneRevenu[], biensDesRevenus as never), P);
    expect(auCentime(revenus.netRecurrent)).toBe(cas.net_recurrent);
    expect(auCentime(revenus.foyer.net)).toBe(cas.net_foyer);
    // Les loyers bruts (70 %), facultatifs dans le corpus.
    if (cas.brut_locatif !== undefined) expect(auCentime(revenus.brutLocatif)).toBe(cas.brut_locatif);
    if (cas.imposable_foyer !== undefined) expect(auCentime(revenus.foyer.imposable)).toBe(cas.imposable_foyer);
    if (cas.net_par_titulaire !== undefined) {
      expect(Object.fromEntries(Object.entries(revenus.parTitulaire).map(([t, v]) => [t, auCentime(v.net)]))).toEqual(cas.net_par_titulaire);
    }
    expect(revenus.details
      .filter((d) => d.ligne.origine === "bien_locatif")
      .map((d) => ({ source: d.ligne.source, net: auCentime(d.net) }))).toEqual(cas.lignes_derivees);
  });
});

describe("robustesse, mêmes lectures qu'au serveur", () => {
  it("un montant stocké en nombre ne fait plus planter l'écran", () => {
    expect(montantEnNombre(1500 as unknown as string)).toBe(1500);
    const fiche = { biensImmobiliers: [{ type: "Investissement locatif", loyerAnnuel: 12000, regimeFiscalLoyers: "reel", chargesDeductibles: 2000 }] };
    const revenus = synthese(lignesDuBilan([], fiche.biensImmobiliers as never), P);
    // Le loyer brut compte ; les 2 000 de charges, en nombre aussi, dans l'imposable.
    expect(revenus.netRecurrent).toBe(12000);
    expect(revenus.foyer.imposable).toBe(10000);
  });

  it("une ligne `recurrent: null` est récurrente, comme au serveur", () => {
    const lignes = [{ id: "r1", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "50000", recurrent: null }];
    expect(synthese(lignes as unknown as LigneRevenu[], P).netRecurrent).toBe(50000);
  });
});

describe("une date ISO à un chiffre, même âge qu'au serveur", () => {
  it("« 1986-5-12 » : 40 ans au 2026-11-24", () => {
    expect(ageDepuis("1986-5-12", jour("2026-11-24"))).toBe(40);
    expect(ageDepuis("1986-13-12", jour("2026-11-24"))).toBeNull();
  });
});
