/**
 * Le patrimoine net par détenteur. La somme des lignes est le patrimoine
 * net ; les crédits suivent leur répartition. Cas chiffrés refaits à la main.
 */
import { describe, expect, it } from "vitest";

import { passifDuBilan, type Credit } from "@/lib/bilan-credits";
import { montantEnNombre } from "@/lib/formats";
import {
  CLE_COMMUN, CLE_ENFANTS, contributionsDuPatrimoineNet, type EntreePatrimoineNet, type ResolutionDetenteurs,
} from "@/lib/patrimoine-par-detenteur";
import { CLE_NON_ATTRIBUE, detenteursDuFoyer, repartitionParPersonne } from "@/lib/repartition-par-personne";

const RESOLUTION: ResolutionDetenteurs = {
  personnes: ["personne1", "personne2"],
  cibleDe: (a) => {
    if (!a || a === "Commun") return "Commun";
    if (a.startsWith("enfant:") || a === "personne1" || a === "personne2") return a;
    return null;
  },
  cleDePosition: (p) => p,
};

const credit = (c: Partial<Credit>): Credit => ({ id: crypto.randomUUID(), type: "consommation", titulaire: "foyer", ...c });

const vide: EntreePatrimoineNet = { biens: [], placements: [], liquidites: [], societes: [], titres: [], credits: [] };

/** Romy (Madame, personne1) et Jean (personne2). */
const repartir = (entree: EntreePatrimoineNet, couple = true) => {
  const contributions = contributionsDuPatrimoineNet(entree, RESOLUTION, montantEnNombre);
  const r = repartitionParPersonne(detenteursDuFoyer({
    personnes: [{ cle: "personne1", libelle: "Romy" }, { cle: "personne2", libelle: "Jean" }],
    commun: { cle: CLE_COMMUN, libelle: "Commun" },
    couple,
    enfants: contributions.some((c) => c.cle === CLE_ENFANTS) ? { cle: CLE_ENFANTS, libelle: "Enfants" } : null,
  }), contributions);
  return { r, net: contributions.reduce((s, c) => s + c.montant, 0) };
};
const lignes = (r: ReturnType<typeof repartitionParPersonne>) => r.lignes.map((l) => [l.libelle, l.montant, l.pourcentage]);

/* Maison 400 000 en commun, son prêt 150 000 (rattaché) ; assurance-vie de Romy
   100 000 ; PEA de Jean 50 000 ; studio d'un enfant 80 000 ; liquidités communes
   d'avant 10 000 ; crédit auto au nom de Romy 20 000.
   Romy 100 000 - 20 000 = 80 000 ; Jean 50 000 ; Commun 400 000 - 150 000 + 10 000
   = 260 000 ; Enfants 80 000. Net : 640 000 - 170 000 = 470 000.
   % : 17,02 / 10,64 / 55,32 / 17,02 -> 17 / 11 / 55 / 17 (plus fort reste). */
const CAS: EntreePatrimoineNet = {
  biens: [
    { valeur: "400000", attribution: "Commun" },
    { valeur: "80000", attribution: "enfant:e1" },
  ],
  placements: [
    { encours: "100000", attribution: "personne1" },
    { encours: "50000", attribution: "personne2" },
  ],
  liquidites: [{ cle: "personne1", montant: 0 }, { cle: "personne2", montant: 0 }, { cle: "Commun", montant: 10_000 }],
  societes: [],
  titres: [],
  credits: [
    credit({ type: "immo_rp", bien_id: "bien:0", titulaire: "foyer", capital_restant_du: "150000" }),
    credit({ type: "auto", titulaire: "personne1", capital_restant_du: "20000" }),
  ],
};

describe("le patrimoine net par détenteur", () => {
  it("le cas chiffré : crédit en commun, crédit au nom de Madame, bien d'un enfant ; somme = net", () => {
    const { r, net } = repartir(CAS);
    expect(net).toBe(470_000);
    expect(net).toBe(400_000 + 80_000 + 100_000 + 50_000 + 10_000 - passifDuBilan(CAS.credits, CAS.biens));
    expect(lignes(r)).toEqual([
      ["Romy", 80_000, 17], ["Jean", 50_000, 11], ["Commun", 260_000, 55], ["Enfants", 80_000, 17],
    ]);
    expect(r.total).toBe(470_000);
  });

  it("un bien à 70 / 30 : sa valeur et son prêt se partagent selon les parts", () => {
    const { r, net } = repartir({
      ...vide,
      biens: [{
        valeur: "300000", attribution: "Commun",
        detenteurs: [{ ref: "personne1", part: "70" }, { ref: "personne2", part: "30" }],
      }],
      credits: [credit({ type: "immo_locatif", bien_id: "bien:0", titulaire: "foyer", capital_restant_du: "100000" })],
    });
    expect(net).toBe(200_000);
    // Romy 210 000 - 70 000 ; Jean 90 000 - 30 000.
    expect(lignes(r)).toEqual([["Romy", 140_000, 70], ["Jean", 60_000, 30], ["Commun", 0, 0]]);
  });

  it("la ligne posée vide par « Ajouter un détenteur » ne compte pas", () => {
    const { r, net } = repartir({
      ...vide,
      biens: [{
        valeur: "300000", attribution: "Commun",
        detenteurs: [{ ref: "personne1", part: "70" }, { ref: "personne2", part: "30" }, { ref: "", part: "" }],
      }],
    });
    expect(net).toBe(300_000);
    // 300 000 x 70 % = 210 000 ; x 30 % = 90 000 : comme sans la ligne vide.
    expect(lignes(r)).toEqual([["Romy", 210_000, 70], ["Jean", 90_000, 30], ["Commun", 0, 0]]);
    // Une ligne vide et une seule personne : le détenteur du bien (pas de partage).
    const seule = repartir({
      ...vide,
      biens: [{ valeur: "300000", attribution: "personne1", detenteurs: [{ ref: "personne1", part: "100" }, { ref: "", part: "" }] }],
    });
    expect(lignes(seule.r)).toEqual([["Romy", 300_000, 100], ["Jean", 0, 0], ["Commun", 0, 0]]);
  });

  it("des parts qui ne font pas 100 % ou un démembrement : le détenteur du bien, rien de deviné", () => {
    const parts = repartir({
      ...vide,
      biens: [{ valeur: "100000", attribution: "Commun", detenteurs: [{ ref: "personne1", part: "60" }, { ref: "personne2", part: "30" }] }],
    });
    expect(lignes(parts.r)).toEqual([["Romy", 0, 0], ["Jean", 0, 0], ["Commun", 100_000, 100]]);
    const demembre = repartir({
      ...vide,
      biens: [{
        valeur: "100000", attribution: "personne2",
        detenteurs: [{ ref: "personne1", part: "100", droit: "usufruit" }, { ref: "personne2", part: "100", droit: "nue_propriete" }],
      }],
    });
    expect(lignes(demembre.r)).toEqual([["Romy", 0, 0], ["Jean", 100_000, 100], ["Commun", 0, 0]]);
  });

  it("la case d'avant d'un bien sans crédit connu suit le bien ; un crédit sans bien, son titulaire", () => {
    const { r, net } = repartir({
      ...vide,
      biens: [{ valeur: "250000", attribution: "personne2", creditRestant: "50000" }],
      credits: [credit({ type: "travaux", titulaire: "indivision", capital_restant_du: "10000" })],
    });
    expect(net).toBe(190_000);
    expect(lignes(r)).toEqual([["Romy", 0, 0], ["Jean", 200_000, 105], ["Commun", -10_000, -5]]);
  });

  it("un détenteur dont les crédits dépassent les biens : montant et % négatifs, la somme tient", () => {
    const { r, net } = repartir({
      ...vide,
      placements: [{ encours: "300000", attribution: "personne1" }, { encours: "20000", attribution: "personne2" }],
      credits: [credit({ type: "consommation", titulaire: "personne2", capital_restant_du: "70000" })],
    });
    expect(net).toBe(250_000);
    expect(lignes(r)).toEqual([["Romy", 300_000, 120], ["Jean", -50_000, -20], ["Commun", 0, 0]]);
    expect(r.lignes[1].negatif).toBe(true);
  });

  it("un patrimoine net négatif : pas de pourcentage", () => {
    const { r } = repartir({
      ...vide,
      placements: [{ encours: "10000", attribution: "personne1" }],
      credits: [credit({ type: "consommation", titulaire: "personne1", capital_restant_du: "40000" })],
    });
    expect(r.total).toBe(-30_000);
    expect(r.lignes.every((l) => l.pourcentage === null)).toBe(true);
  });

  it("une attribution que rien ne tranche (« Monsieur » ambigu) : « Non attribué », comptée", () => {
    const { r, net } = repartir({ ...vide, placements: [{ encours: "5000", attribution: "Monsieur" }, { encours: "5000", attribution: "personne1" }] });
    expect(net).toBe(10_000);
    expect(r.lignes.at(-1)).toMatchObject({ cle: CLE_NON_ATTRIBUE, montant: 5000, pourcentage: 50 });
  });

  it("foyer d'une personne : sa seule ligne, ni commun ni conjoint à 0 € (bloc non affiché)", () => {
    const { r } = repartir({ ...vide, placements: [{ encours: "90000", attribution: "personne1" }] }, false);
    expect(lignes(r)).toEqual([["Romy", 90_000, 100]]);
  });

  it("foyer d'une personne mariée, un bien « en commun » : la ligne Commun apparaît", () => {
    const { r } = repartir({
      ...vide, biens: [{ valeur: "200000", attribution: "Commun" }], placements: [{ encours: "50000", attribution: "personne1" }],
    }, false);
    expect(lignes(r)).toEqual([["Romy", 50_000, 20], ["Commun", 200_000, 80]]);
  });

  it("sociétés et titres : à leur détenteur ; sans enfant, pas de ligne Enfants", () => {
    const { r, net } = repartir({
      ...vide,
      societes: [{ montant: 120_000, attribution: "personne2" }],
      titres: [{ valeur: "30000", attribution: "personne1" }],
    });
    expect(net).toBe(150_000);
    expect(lignes(r)).toEqual([["Romy", 30_000, 20], ["Jean", 120_000, 80], ["Commun", 0, 0]]);
  });
});

describe("une personne seule, non mariée", () => {
  it("le commun (liquidités d'avant reprises, crédit « foyer ») est à elle : une seule ligne", () => {
    const contributions = contributionsDuPatrimoineNet({
      ...vide,
      placements: [{ encours: "20000", attribution: "Commun" }, { encours: "80000", attribution: "personne1" }],
      credits: [credit({ type: "consommation", titulaire: "foyer", capital_restant_du: "5000" })],
    }, { ...RESOLUTION, commun: "personne1" }, montantEnNombre);
    const r = repartitionParPersonne(detenteursDuFoyer({
      personnes: [{ cle: "personne1", libelle: "Romy" }, { cle: "personne2", libelle: "Personne 2" }],
      commun: { cle: CLE_COMMUN, libelle: "Commun" }, couple: false,
    }), contributions);
    expect(lignes(r)).toEqual([["Romy", 95_000, 100]]);
  });
});
