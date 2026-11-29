import { describe, expect, it } from "vitest";
import { lignesProposeesDesBiens, ligneProposeeDuBien } from "@/lib/dispositif-bien";

const enNombre = (s: string) => Number(String(s).replace(/\s/g, "").replace(",", ".")) || 0;

describe("le dispositif du bien propose sa ligne fiscale", () => {
  it("Pinel acquis en 2022 : réduction de 12 % sur 6 ans, assiette plafonnée à 300 000 €", () => {
    const l = ligneProposeeDuBien(
      { description: "T2 Lyon", dispositifLocatif: "pinel", prixAchat: "360 000", dateAcquisition: "15/03/2022" }, 1, enNombre,
    )!;
    expect(l).toEqual({
      cle: "bien:1:dispositif:pinel", type: "reduction", dispositif: "Pinel", bien: "T2 Lyon",
      montant: 6_000, anneeFin: "2028",
    });
  });

  it("Pinel acquis en 2024 : 9 % sur 6 ans", () => {
    expect(ligneProposeeDuBien({ dispositifLocatif: "pinel", prixAchat: "200000", dateAcquisition: "2024-06-01" }, 0, enNombre)!.montant)
      .toBe(3_000);
  });

  it("Denormandie : 12 % sur 6 ans ; Censi-Bouvard : 11 % sur 9 ans", () => {
    expect(ligneProposeeDuBien({ dispositifLocatif: "denormandie", prixAchat: "150 000" }, 0, enNombre)!.montant).toBe(3_000);
    const censi = ligneProposeeDuBien({ dispositifLocatif: "censi_bouvard", prixAchat: "180 000", dateAcquisition: "2020-01-10" }, 0, enNombre)!;
    expect(censi).toMatchObject({ type: "reduction", dispositif: "Censi-Bouvard", montant: 2_200, anneeFin: "2029" });
  });

  it("déficit foncier au réel : charges moins loyers, plafonné à 10 700 €", () => {
    const base = { dispositifLocatif: "deficit_foncier", regimeFiscalLoyers: "reel", loyerAnnuel: "8 000" };
    expect(ligneProposeeDuBien({ ...base, chargesDeductibles: "12 000" }, 0, enNombre))
      .toMatchObject({ type: "deduction", dispositif: "Déficit foncier", montant: 4_000, anneeFin: "" });
    expect(ligneProposeeDuBien({ ...base, chargesDeductibles: "30 000" }, 0, enNombre)!.montant).toBe(10_700);
    expect(ligneProposeeDuBien({ ...base, chargesDeductibles: "5 000" }, 0, enNombre)!.montant).toBeUndefined();
    expect(ligneProposeeDuBien({ ...base, regimeFiscalLoyers: "micro", chargesDeductibles: "12 000" }, 0, enNombre)!.montant).toBeUndefined();
  });

  /* 16 000 € de loyers nus, au-dessus des 15 000 € du
     micro-foncier, sans régime choisi : le réel s'applique de droit et ses
     charges se déduisent ; le déficit se propose aussi. */
  it("déficit foncier au réel DE DROIT (régime non choisi, loyers au-dessus de 15 000 €)", () => {
    const bien = { dispositifLocatif: "deficit_foncier", regimeLocatif: "nu", loyerAnnuel: "16 000", chargesDeductibles: "20 000" };
    expect(lignesProposeesDesBiens([bien], [], enNombre)[0].montant).toBe(4_000);
    // Sous le seuil, le micro-foncier de droit : pas de déficit.
    expect(lignesProposeesDesBiens([{ ...bien, loyerAnnuel: "12 000" }], [], enNombre)[0].montant).toBeUndefined();
  });

  it("Malraux, Monuments historiques : ligne créée, montant à saisir", () => {
    expect(ligneProposeeDuBien({ dispositifLocatif: "malraux", prixAchat: "400 000" }, 0, enNombre))
      .toMatchObject({ type: "reduction", dispositif: "Malraux", montant: undefined });
    expect(ligneProposeeDuBien({ dispositifLocatif: "monuments_historiques" }, 0, enNombre))
      .toMatchObject({ type: "deduction", dispositif: "Monuments historiques" });
  });

  it("droit commun, LMNP, LMP, ou rien : aucune ligne", () => {
    for (const d of ["droit_commun", "lmnp", "lmp", "", undefined]) {
      expect(ligneProposeeDuBien({ dispositifLocatif: d }, 0, enNombre)).toBeNull();
    }
  });

  it("une ligne confirmée (remplace = sa clé) n'est plus proposée", () => {
    const biens = [{ dispositifLocatif: "pinel", prixAchat: "200 000" }, { dispositifLocatif: "malraux" }];
    const proposees = lignesProposeesDesBiens(
      biens, [{ dispositif: "Pinel", montant: "4 000", anneeFin: "", remplace: "bien:0:dispositif:pinel" }], enNombre,
    );
    expect(proposees.map((l) => l.cle)).toEqual(["bien:1:dispositif:malraux"]);
  });
});

describe("les dispositifs en place, pour le constat « fiscalité non optimisée »", () => {
  it("lignes de Fiscalité, reprises de Charges et dispositifs des biens, sans doublon", async () => {
    const { dispositifsEnPlace } = await import("@/lib/dispositif-bien");
    expect(dispositifsEnPlace(
      [{ dispositif: "Pinel", montant: "", anneeFin: "" }, { dispositif: "", montant: "", anneeFin: "" }, { dispositif: "Autre", montant: "", anneeFin: "" }],
      [{ dispositifLocatif: "pinel" }, { dispositifLocatif: "deficit_foncier" }, { dispositifLocatif: "lmnp" }],
      ["Dons"],
    )).toEqual(["Pinel", "Dons", "Déficit foncier"]);
    expect(dispositifsEnPlace([], [{ dispositifLocatif: "droit_commun" }], [])).toEqual([]);
  });
});

describe("les dispositifs selon la date d'acquisition", () => {
  it("Pinel acquis après 2024 (dispositif fermé) : ligne sans montant proposé", () => {
    const l = ligneProposeeDuBien({ dispositifLocatif: "pinel", prixAchat: "300 000", dateAcquisition: "2025-03-01" }, 0, enNombre)!;
    expect(l.montant).toBeUndefined();
    expect(l.anneeFin).toBe("");
  });
});
