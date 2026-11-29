/**
 * Zone chiffres et encarts : ce que les encarts de Charges d'emprunt, des
 * revenus et de la retraite disent, et comment. Les chiffres ne bougent
 * pas : chaque garde refait le calcul à la main sur un foyer de référence
 * (salaires 45 000 + 38 000, un T2 loué 15 000 € bruts au réel pour 7 000 €
 * nets, un prêt de 200 000 € à 1,5 % sur 240 mois).
 *
 * - tuiles à 12 px, `p-3`, libellé et valeur séparés ; unités.
 * - l'endettement dit sa base, celle du calcul.
 * - légendes des anneaux à 14 px, valeur et part, « Commun » distinct.
 * - libellés au-dessus des champs de la retraite, pension à l'euro.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";

import { BlocCredits } from "@/components/crm/BlocCredits";
import { BlocRevenus } from "@/components/crm/BlocRevenus";
import { LigneRetraite } from "@/components/crm/BlocRetraite";
import { syntheseCredits, type Credit } from "@/lib/bilan-credits";
import type { LigneRevenu, ParametresBilan, ReferentielBilan } from "@/lib/bilan-revenus";
import { COULEUR_COMMUN, PALETTE_GRAPHES } from "@/lib/graphes";
import { mensuelAffiche } from "@/lib/pension-mensuelle";

const sansEspaces = (t: string | null | undefined) => (t ?? "").replace(/[\xa0\u202f]/g, " ");

const ENDETTEMENT = {
  seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5,
  taux_reference_20_ans_pct: 3.5, taux_reference_25_ans_pct: 4,
};
const REFERENTIEL_CREDITS = {
  parametres: { endettement: ENDETTEMENT },
  credits: {
    types: [{ code: "immo_rp", libelle: "Immobilier - résidence principale", immobilier: true }],
    natures: [{ code: "amortissable", libelle: "Amortissable" }],
    garanties: [{ code: "aucune", libelle: "Aucune" }],
  },
} as unknown as ReferentielBilan;

/** Le prêt de référence : 200 000 € à 1,5 % sur 240 mois depuis le 01/03/2020. */
const unPret: Credit = {
  id: "c1", type: "immo_rp", libelle: "Prêt", preteur: "Banque Exemple", titulaire: "foyer", bien_id: null,
  nature: "amortissable", periodicite: "mensuelle", capital_initial: "200000", taux_nominal_pct: "1,5",
  duree_mois: "240", date_deblocage: "2020-03-01",
};
/** Revenus du foyer : 45 000 + 38 000 + 7 000 nets de loyers = 90 000 ; 15 000 de loyers bruts. */
const REVENUS = { netRecurrent: 90000, netLocatif: 7000, brutLocatif: 15000 };

function afficherCredits(revenus: typeof REVENUS | { netRecurrent: number; netLocatif: number } = REVENUS) {
  return render(
    <BlocCredits
      credits={[unPret]} biens={[]}
      personnes={[{ cle: "personne1", libelle: "Paul" }, { cle: "personne2", libelle: "Marie" }]}
      referentiel={REFERENTIEL_CREDITS} revenus={revenus} onChange={vi.fn()}
    />,
  );
}

describe("Le recalcul à la main ne bouge pas", () => {
  it("mensualité 965,09, base 7 791,67 €/mois, taux 12,39 %, mensualité disponible 1 762 €", () => {
    const r = syntheseCredits([unPret], { endettement: ENDETTEMENT } as unknown as ParametresBilan, REVENUS, new Date("2026-11-25"));
    // 200 000 × 0,00125 / (1 - 1,00125^-240) = 965,09 (et non 965,08).
    expect(r.mensualitesAvecAssurance).toBeCloseTo(965.09, 2);
    // (90 000 - 7 000 + 70 % × 15 000) / 12 = 93 500 / 12.
    expect(r.loyersRetenusAnnuels).toBeCloseTo(10500, 6);
    expect(r.revenusRetenusMensuels).toBeCloseTo(7791.67, 2);
    // La base dite est CELLE du taux, pas une seconde formule.
    expect(r.tauxEndettementBancairePct).toBeCloseTo((r.mensualitesAvecAssurance / r.revenusRetenusMensuels) * 100, 10);
    expect(r.tauxEndettementBancairePct).toBeCloseTo(12.39, 2);
    expect(r.capaciteResiduelleMensuelle).toBeCloseTo(0.35 * 7791.67 - 965.09, 1);
  });

  it("pensions versées : la base reste les revenus, les pensions s'ajoutent aux charges (taux 14,95 %)", () => {
    const r = syntheseCredits([unPret], { endettement: ENDETTEMENT } as unknown as ParametresBilan,
      { ...REVENUS, pensionsVersees: 2400 }, new Date("2026-11-25"));
    expect(r.revenusRetenusMensuels).toBeCloseTo(7791.67, 2);
    // (965,09 + 2 400 / 12) / 7 791,67 = 14,95 %.
    expect(r.tauxEndettementBancairePct).toBeCloseTo(((965.09 + 200) / 7791.67) * 100, 2);
  });

  it("sans loyers bruts servis, le net locatif tient lieu de loyers : (83 000 + 70 % × 7 000) / 12", () => {
    const r = syntheseCredits([unPret], { endettement: ENDETTEMENT } as unknown as ParametresBilan,
      { netRecurrent: 90000, netLocatif: 7000 }, new Date("2026-11-25"));
    expect(r.loyersRetenusAnnuels).toBeCloseTo(4900, 6);
    expect(r.revenusRetenusMensuels).toBeCloseTo(87900 / 12, 6);
  });
});

describe("les tuiles de Charges d'emprunt respirent", () => {
  it("12 px au moins, padding des tuiles de l'application, libellé et valeur séparés", () => {
    afficherCredits();
    for (const id of ["totaux-emprunt", "synthese-emprunt"]) {
      const zone = screen.getByTestId(id);
      expect(zone.outerHTML).not.toMatch(/text-\[0\.6875rem\]|text-\[1[01]px\]/);
    }
    const tuiles = [...screen.getByTestId("synthese-emprunt").querySelectorAll(".grid > div")];
    expect(tuiles.length).toBe(4);
    for (const tuile of tuiles) {
      expect(tuile.className).toMatch(/\bp-3\b/);
      expect(tuile.className).not.toMatch(/\bp-2\b/);
      expect(tuile.className).toMatch(/\bspace-y-1\b/);
      expect(tuile.firstElementChild?.className).toMatch(/\btext-xs\b/);
    }
    // Les deux totaux sur la grille des lignes, 12 px de
    // chaque côté (l'encart des lignes) et 12 px en hauteur, comme une tuile.
    const totaux = screen.getByTestId("totaux-emprunt");
    expect(totaux.className.split(" ")).toEqual(expect.arrayContaining(["px-3", "py-3", "bg-muted/30"]));
    for (const libelle of ["Passif total", "Total des mensualités"]) {
      expect(within(totaux).getByText(libelle).className).toMatch(/\btext-xs\b/);
    }
  });

  it("« Total des mensualités » dit €/mois", () => {
    afficherCredits();
    const total = within(screen.getByTestId("totaux-emprunt")).getByText("Total des mensualités").closest("div") as HTMLElement;
    expect(sansEspaces(total.lastElementChild?.textContent)).toBe("965 €/mois");
  });
});

describe("l'endettement dit sa base", () => {
  it("loyers dans le calcul : « Revenus retenus 7 792 €/mois (loyers à 70 %) » sous le taux de 12,4 %", () => {
    afficherCredits();
    const taux = screen.getByText("Taux d'endettement actuel").parentElement as HTMLElement;
    expect(sansEspaces(taux.children[1].textContent)).toBe("12,4 %");
    expect(sansEspaces(within(taux).getByTestId("base-endettement").textContent))
      .toBe("Revenus retenus 7 792 €/mois (loyers à 70 %)");
    // La mensualité disponible, inchangée : 35 % × 7 791,67 - 965,09 = 1 762.
    expect(sansEspaces(screen.getByText(/Mensualité disponible/).nextElementSibling?.textContent)).toBe("1 762 €/mois");
  });

  it("sans loyer, rien à préciser : pas de mention", () => {
    afficherCredits({ netRecurrent: 83000, netLocatif: 0 });
    expect(screen.queryByTestId("base-endettement")).toBeNull();
  });
});

const REFERENTIEL_REVENUS = {
  revenus: {
    categories: [
      { code: "traitements_salaires", libelle: "Traitements et salaires", regimes: [], sous_types: [], abattements: ["forfaitaire"], locative: false, recurrente: true },
      { code: "rcm_dividendes", libelle: "Dividendes", regimes: [{ code: "pfu", libelle: "PFU" }], sous_types: [], abattements: ["micro"], locative: false, recurrente: true },
    ],
    titulaires: ["personne1", "personne2", "foyer"],
    periodicites: [{ code: "annuelle", libelle: "Annuelle", occurrences: 1 }],
  },
  parametres: {
    millesime: 2026,
    precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
    endettement: ENDETTEMENT,
    retraite: {},
    revenus: { traitements_salaires: { abattement_pct: 10, plancher_euros: 504, plafond_euros: 14426 } },
  },
  hypotheses: [],
} as unknown as ReferentielBilan;
const PERSONNES = [
  { cle: "personne1" as const, libelle: "Paul LEFORT" },
  { cle: "personne2" as const, libelle: "Marie LEFORT" },
];
const LIGNES: LigneRevenu[] = [
  { id: "a", titulaire: "personne1", categorie: "traitements_salaires", libelle: "Salaire", montant_net: "45000" },
  { id: "b", titulaire: "personne2", categorie: "traitements_salaires", libelle: "Salaire", montant_net: "38000" },
  { id: "c", titulaire: "foyer", categorie: "rcm_dividendes", regime: "pfu", libelle: "Dividendes", montant_net: "7000" },
];

describe("la légende des anneaux de revenus", () => {
  const legende = (nom: string) => screen.getByRole("list", { name: `Légende : ${nom}` });
  const lignesDe = (nom: string) => within(legende(nom)).getAllByRole("listitem").map((li) => ({
    nom: li.children[1].textContent,
    part: sansEspaces(li.children[2].textContent),
    valeur: sansEspaces(li.children[3].textContent),
    couleur: (li.children[0] as HTMLElement).style.backgroundColor,
  }));

  /* Les barres, mêmes colonnes que la légende. */
  it("par personne : nom, part et montant, 14 px ; Commun gris, distinct des deux personnes", () => {
    render(<BlocRevenus lignes={LIGNES} biens={[]} personnes={PERSONNES} referentiel={REFERENTIEL_REVENUS} onChange={vi.fn()} />);
    const liste = screen.getByRole("list", { name: "Répartition par personne" });
    const parts = within(liste).getAllByRole("listitem").map((li) => ({
      nom: li.children[0].textContent,
      part: sansEspaces(li.children[2].textContent),
      valeur: sansEspaces(li.children[3].textContent),
      couleur: (li.children[1].firstElementChild as HTMLElement).style.backgroundColor,
    }));
    // 45 000 / 90 000 = 50 % ; 38 000 = 42,2 % ; 7 000 = 7,8 % : 50 + 42 + 8 = 100.
    expect(parts.map(({ nom, part, valeur }) => [nom, part, valeur])).toEqual([
      ["Paul LEFORT", "50 %", "45 000 €/an"],
      ["Marie LEFORT", "42 %", "38 000 €/an"],
      ["Commun", "8 %", "7 000 €/an"],
    ]);
    expect(new Set(parts.map((p) => p.couleur)).size).toBe(3);
    expect(parts[2].couleur).toBe(COULEUR_COMMUN);
    // L'or et l'alerte partagent la teinte 35 : jamais l'alerte à côté de l'or.
    expect(parts.map((p) => p.couleur)).not.toContain(PALETTE_GRAPHES[2]);
    expect(liste.className).toMatch(/\btext-sm\b/);
  });

  it("par catégorie : la même légende chiffrée", () => {
    render(<BlocRevenus lignes={LIGNES} biens={[]} personnes={PERSONNES} referentiel={REFERENTIEL_REVENUS} onChange={vi.fn()} />);
    expect(lignesDe("Répartition par catégorie").map(({ part, valeur }) => [part, valeur])).toEqual([
      ["92 %", "83 000 €/an"],
      ["8 %", "7 000 €/an"],
    ]);
  });
});

describe("la ligne Retraite", () => {
  const monter = (pension: string) => render(
    <LigneRetraite libelle="Marie LEFORT" ageDepart="64" pension={pension} surModifier={vi.fn()} />,
  );

  /* « Libellés au-dessus des champs » : remplacé par un seul en-tête de
     colonnes pour tout le bloc (`bloc-retraite.test.tsx`). */

  it("20 000 €/an stockés se lisent « 1 667 » €/mois, jamais « 1 666.67 »", () => {
    monter("20000");
    const champ = screen.getByLabelText("Pension de retraite estimée de Marie LEFORT") as HTMLInputElement;
    expect(sansEspaces(champ.value)).toBe("1 667");
    expect(mensuelAffiche("20000")).toBe("1667");
    expect(mensuelAffiche("")).toBe("");
  });
});
