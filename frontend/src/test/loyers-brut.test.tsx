/**
 * Un revenu foncier remonte dans Revenus à son LOYER BRUT annuel, avant
 * abattement (micro) ou frais réels (réel) : 10 000 de loyers saisis se
 * lisent 10 000, pas 5 000. Le brut remonte dans les revenus ;
 * l'imposable (Fiscalité) applique ensuite l'abattement ou les frais. Au réel, les frais se disent entre parenthèses dans la colonne du
 * régime, au format du micro (« Micro-foncier (30 %) »).
 *
 * Mêmes cas, mêmes chiffres que `backend/tests/test_loyers_brut.py`.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { BlocRevenus } from "@/components/crm/BlocRevenus";
import {
  lignesDuBilan, synthese, type LigneRevenu, type ParametresBilan, type ReferentielBilan,
} from "@/lib/bilan-revenus";
import { revenusDuFoyerCalcules } from "@/lib/impot-revenu";
import { revenuImposableEstime } from "@/lib/estimation-impot";
import { precautionProposee } from "@/lib/bilan-precaution";

const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {
    traitements_salaires: { abattement_pct: 10, plancher_euros: 509, plafond_euros: 14555 },
    micro_foncier: { abattement_pct: 30, plancher_euros: 0 },
    micro_bic_service: { abattement_pct: 50, plancher_euros: 305 },
  },
} as unknown as ParametresBilan;

const LOCATIF = { type: "Investissement locatif", description: "T2 Tours", attribution: "personne1" };
const micro = (loyer: string, extra: Record<string, unknown> = {}) => ({ ...LOCATIF, loyerAnnuel: loyer, regimeFiscalLoyers: "micro", ...extra });
const reel = (loyer: string, charges: string, extra: Record<string, unknown> = {}) => ({
  ...LOCATIF, loyerAnnuel: loyer, regimeFiscalLoyers: "reel", chargesDeductibles: charges, ...extra,
});

const calculer = (biens: Record<string, unknown>[], saisies: LigneRevenu[] = [], parametres = P) =>
  synthese(lignesDuBilan(saisies, biens as never), parametres);

describe("le loyer brut remonte, l'imposable applique l'abattement ou les frais", () => {
  it("micro 10 000 € : revenus 10 000, imposable 7 000", () => {
    const s = calculer([micro("10000")]);
    expect(s.details.map((d) => [d.net, d.imposable])).toEqual([[10000, 7000]]);
    expect(s.foyer).toMatchObject({ net: 10000, imposable: 7000 });
  });

  it("réel 10 000 € et 5 000 € de frais : revenus 10 000, imposable 5 000, frais 5 000", () => {
    const s = calculer([reel("10000", "5000")]);
    const [d] = s.details;
    expect([d.net, d.netEstime, d.imposable, d.abattement.montant]).toEqual([10000, false, 5000, 5000]);
    expect(s.foyer).toMatchObject({ net: 10000, imposable: 5000 });
  });

  it("le taux d'abattement du micro vient du réglage du cabinet (40 % : imposable 6 000)", () => {
    const regle = { ...P, revenus: { ...P.revenus, micro_foncier: { abattement_pct: 40, plancher_euros: 0 } } } as ParametresBilan;
    expect(calculer([micro("10000")], [], regle).foyer).toMatchObject({ net: 10000, imposable: 6000 });
  });

  it("frais au-delà des loyers (déficit foncier) : revenus 10 000, imposable 0, jamais négatif (règle en place)", () => {
    const s = calculer([reel("10000", "12000")]);
    expect(s.details.map((d) => [d.net, d.imposable, d.abattement.montant])).toEqual([[10000, 0, 10000]]);
  });

  it("micro CHOISI au-delà de 15 000 € : le choix du bien prime (règle en place), 20 000 et imposable 14 000", () => {
    const s = calculer([micro("20000")]);
    expect(s.details[0].ligne.regime).toBe("micro_foncier");
    expect(s.foyer).toMatchObject({ net: 20000, imposable: 14000 });
  });

  it("sans régime choisi au-delà de 15 000 € : réel de droit, ses charges déduites de l'imposable seulement", () => {
    const s = calculer([{ ...LOCATIF, loyerAnnuel: "20000", chargesDeductibles: "3000" }]);
    expect(s.details[0].ligne.regime).toBe("reel");
    expect(s.foyer).toMatchObject({ net: 20000, imposable: 17000 });
  });

  it("bien de Madame : la ligne et la répartition par personne vont à Madame, au brut", () => {
    const s = calculer([reel("10000", "5000", { attribution: "personne2" })]);
    expect(s.details[0].ligne.titulaire).toBe("personne2");
    expect(s.parTitulaire.personne2).toMatchObject({ net: 10000, imposable: 5000 });
    expect(s.parTitulaire.personne1.net).toBe(0);
  });

  it("bien en Commun : la ligne va au foyer, au brut", () => {
    const s = calculer([reel("10000", "5000", { attribution: "foyer" })]);
    expect(s.parTitulaire.foyer).toMatchObject({ net: 10000, imposable: 5000 });
  });

  it("bien détenu 60 / 40 au réel : 6 000 et 4 000 de revenus, 3 000 et 2 000 imposables", () => {
    const s = calculer([reel("10000", "5000", {
      attribution: "foyer", repartition: [{ titulaire: "personne1", part: 60 }, { titulaire: "personne2", part: 40 }],
    })]);
    expect(s.details.map((d) => [d.ligne.titulaire, d.net, d.imposable])).toEqual([
      ["personne1", 6000, 3000], ["personne2", 4000, 2000],
    ]);
  });

  it("deux biens, un micro et un réel : revenus 20 000, imposable 7 000 + 5 000", () => {
    const s = calculer([micro("10000"), reel("10000", "5000", { description: "Studio" })]);
    expect(s.details.map((d) => [d.net, d.imposable])).toEqual([[10000, 7000], [10000, 5000]]);
    expect(s.parCategorie.fonciers).toMatchObject({ net: 20000, imposable: 12000 });
    // Revenus du foyer de Fiscalité au brut, revenu imposable estimé au net.
    expect(revenusDuFoyerCalcules(s.details)).toBe(20000);
    expect(revenuImposableEstime(s.details, 0)).toBe(12000);
  });

  it("meublé au réel : le loyer brut aussi, ses charges dans l'imposable", () => {
    const s = calculer([reel("10000", "5000", { regimeLocatif: "bic" })]);
    expect(s.details.map((d) => [d.ligne.categorie, d.net, d.imposable])).toEqual([["bic", 10000, 5000]]);
  });

  it("loyer vide ou nul : aucune ligne, aucun revenu", () => {
    for (const loyer of ["", "0"]) {
      const s = calculer([reel(loyer, "5000")]);
      expect(s.details).toEqual([]);
      expect(s.foyer).toMatchObject({ net: 0, imposable: 0 });
    }
  });

  it("endettement bancaire inchangé : les loyers y comptent toujours bruts à 70 %", () => {
    const salaire: LigneRevenu = { id: "s", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "36000" };
    const s = calculer([reel("10000", "5000")], [salaire]);
    expect([s.netRecurrent, s.netLocatif, s.brutLocatif]).toEqual([46000, 10000, 10000]);
    // 36 000 + 10 000 x 70 % : 43 000, comme avant (41 000 - 5 000 + 7 000).
    expect(s.netRecurrent - s.netLocatif + s.brutLocatif * 0.7).toBe(43000);
    // La précaution proposée lit les revenus récurrents : 46 000 / 12 x 3.
    expect(precautionProposee(s.netRecurrent, 3)).toBe(11500);
  });
});

describe("anciennes données, ni double soustraction ni double ajout", () => {
  it("une ligne saisie qui remplace le loyer du bien (fiche d'avant) : seule elle compte, son net fait foi", () => {
    const copie: LigneRevenu = { id: "r", titulaire: "personne1", categorie: "fonciers", montant_net: "5000", remplace: "bien:0:loyer" };
    const s = calculer([reel("10000", "5000")], [copie]);
    expect(s.details.map((d) => [d.ligne.id, d.net])).toEqual([["r", 5000]]);
    expect(s.foyer.net).toBe(5000);
  });

  it("un revenu foncier saisi au réel (10 000, frais 5 000) : revenus 10 000, imposable 5 000, comme le bien", () => {
    const saisie: LigneRevenu = {
      id: "r", titulaire: "personne1", categorie: "fonciers", montant_net: "10000",
      abattement: "frais_reels", frais_reels: "5000",
    };
    expect(calculer([], [saisie]).foyer).toMatchObject({ net: 10000, imposable: 5000 });
  });

  it("charges détaillées d'avant (copropriété, gestion) sur un bien au réel : déduites une fois, de l'imposable", () => {
    const bien = { ...LOCATIF, loyerAnnuel: "10000", regimeFiscalLoyers: "reel", chargesCopropriete: "3000", fraisGestion: "2000" };
    expect(calculer([bien]).foyer).toMatchObject({ net: 10000, imposable: 5000 });
  });

  it("loyer d'avant au mois (loyerMensuel) au réel : 12 x 1 000 = 12 000 de revenus, imposable 7 000", () => {
    const bien = { ...LOCATIF, loyerMensuel: "1000", regimeFiscalLoyers: "reel", chargesDeductibles: "5000" };
    expect(calculer([bien]).foyer).toMatchObject({ net: 12000, imposable: 7000 });
  });
});

const REFERENTIEL = {
  revenus: { categories: [], titulaires: ["personne1", "personne2", "foyer"], periodicites: [] },
  parametres: P,
  hypotheses: [],
} as unknown as ReferentielBilan;
const PERSONNES = [
  { cle: "personne1" as const, libelle: "Gisèle WEBER" },
  { cle: "personne2" as const, libelle: "Pierre WEBER" },
];
const texte = (el: HTMLElement) => (el.textContent ?? "").replace(/[\u202f\xa0]/g, " ");

function monter(biens: Record<string, unknown>[], lignes: LigneRevenu[] = []) {
  render(
    <BlocRevenus lignes={lignes} biens={biens as never} personnes={PERSONNES} referentiel={REFERENTIEL} onChange={vi.fn()} />,
  );
  return screen.getAllByTestId("ligne-revenu");
}

describe("à l'écran : le loyer brut en montant, les frais entre parenthèses au format du micro", () => {
  it("réel 10 000 / 5 000 : « 10 000 €/an », « Réel (frais 5 000 €/an) », plus de « net de charges »", () => {
    const [ligne] = monter([reel("10000", "5000")]);
    expect(texte(within(ligne).getByTestId("montant-du-revenu"))).toBe("10 000 €/an");
    expect(texte(within(ligne).getByTestId("regime-du-revenu"))).toBe("Réel (frais 5 000 €/an)");
    expect(within(ligne).queryByTestId("net-du-loyer")).toBeNull();
    expect(within(ligne).queryByTestId("loyers-du-bien")).toBeNull();
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("10 000 €/an");
  });

  it("micro 10 000 : « 10 000 €/an », « Micro-foncier (30 %) »", () => {
    const [ligne] = monter([micro("10000")]);
    expect(texte(within(ligne).getByTestId("montant-du-revenu"))).toBe("10 000 €/an");
    expect(texte(within(ligne).getByTestId("regime-du-revenu"))).toBe("Micro-foncier (30 %)");
  });

  it("déficit foncier : les frais saisis se lisent entiers, « Réel (frais 12 000 €/an) »", () => {
    const [ligne] = monter([reel("10000", "12000")]);
    expect(texte(within(ligne).getByTestId("montant-du-revenu"))).toBe("10 000 €/an");
    expect(texte(within(ligne).getByTestId("regime-du-revenu"))).toBe("Réel (frais 12 000 €/an)");
  });

  it("réel de droit (régime non choisi, au-delà du seuil) : les frais se disent aussi", () => {
    const [ligne] = monter([{ ...LOCATIF, loyerAnnuel: "20000", chargesDeductibles: "3000" }]);
    expect(texte(within(ligne).getByTestId("montant-du-revenu"))).toBe("20 000 €/an");
    // Le régime retenu se dit, comme la Fiscalité.
    expect(texte(within(ligne).getByTestId("regime-du-revenu"))).toBe("Régime à choisir · réel retenu (frais 3 000 €/an)");
  });

  it("réel sans charges : « Réel », sans parenthèse vide", () => {
    const [ligne] = monter([reel("10000", "")]);
    expect(texte(within(ligne).getByTestId("regime-du-revenu"))).toBe("Réel");
  });

  it("micro et réel ensemble : l'en-tête somme les loyers bruts, 20 000", () => {
    const lignes = monter([micro("10000"), reel("10000", "5000", { description: "Studio" })]);
    expect(lignes.map((l) => texte(within(l).getByTestId("montant-du-revenu")))).toEqual(["10 000 €/an", "10 000 €/an"]);
    expect(texte(screen.getByTestId("revenus-net-foyer"))).toBe("20 000 €/an");
  });

  it("un revenu saisi aux frais réels se dit au même format : « Frais réels (3 000 €/an) »", () => {
    const [ligne] = monter([], [{
      id: "r", titulaire: "personne1", categorie: "fonciers", montant_net: "10000", abattement: "frais_reels", frais_reels: "3000",
    }]);
    expect(texte(within(ligne).getByTestId("regime-du-revenu"))).toBe("Frais réels (3 000 €/an)");
  });
});
