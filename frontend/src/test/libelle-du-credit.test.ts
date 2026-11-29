/**
 * Le libellé d'un crédit immobilier ne se
 * saisit plus, il se génère selon le bien : « Prêt résidence principale ·
 * [bien] ». Un autre crédit garde son libellé libre. Jumelle de
 * `bilan_credits.libelle_du_credit` (back), mêmes cas.
 */
import { describe, expect, it } from "vitest";

import {
  creditImmobilierDuBien, enregistrerCredit, estCreditImmobilier, libelleDuCredit, libellesDesCredits, repriseDuCreditRestant, type Credit,
} from "@/lib/bilan-credits";

const credit = (patch: Partial<Credit>): Credit => ({ id: "c", type: "immo_rp", titulaire: "foyer", ...patch });

describe("libelleDuCredit", () => {
  it("se génère selon le type du bien, avec son nom", () => {
    const c = credit({ bien_id: "bien:0", libelle: "Saisi d'avant" });
    expect(libelleDuCredit(c, { type: "Résidence principale", description: "Maison de Tours" })).toBe("Prêt résidence principale · Maison de Tours");
    expect(libelleDuCredit(c, { type: "Investissement locatif", description: "T2 Lyon" })).toBe("Prêt investissement locatif · T2 Lyon");
    expect(libelleDuCredit(c, { type: "SCPI", description: "SCPI Rivoli" })).toBe("Prêt investissement locatif · SCPI Rivoli");
    expect(libelleDuCredit(c, { type: "Résidence secondaire", description: "Chalet" })).toBe("Prêt résidence secondaire · Chalet");
  });

  it("un prêt relais se nomme comme tel, quel que soit le bien", () => {
    expect(libelleDuCredit(credit({ type: "relais", bien_id: "bien:0" }), { type: "Résidence principale", description: "Maison" }))
      .toBe("Prêt relais · Maison");
  });

  it("sans nom de bien, le seul type ; sans bien, le type du crédit", () => {
    expect(libelleDuCredit(credit({ bien_id: "bien:0" }), { type: "Résidence principale", description: "" })).toBe("Prêt résidence principale");
    expect(libelleDuCredit(credit({ type: "immo_locatif", bien_id: null }))).toBe("Prêt investissement locatif");
    expect(libelleDuCredit(credit({ type: "autre", bien_id: "bien:3" }))).toBe("Prêt immobilier");
  });

  it("un autre crédit garde son libellé libre, sinon le libellé de son type", () => {
    const types = [{ code: "auto", libelle: "Crédit auto" }];
    expect(libelleDuCredit(credit({ type: "auto", libelle: " Voiture " }), undefined, types)).toBe("Voiture");
    expect(libelleDuCredit(credit({ type: "auto", libelle: "" }), undefined, types)).toBe("Crédit auto");
    expect(libelleDuCredit(credit({ type: "travaux", libelle: "" }))).toBe("Crédit");
  });

  it("un crédit travaux ou auto rattaché à un bien garde son libellé libre", () => {
    const maison = { type: "Résidence principale", description: "Maison" };
    expect(libelleDuCredit(credit({ type: "travaux", bien_id: "bien:0", libelle: "Toiture" }), maison)).toBe("Toiture");
    const types = [{ code: "auto", libelle: "Crédit auto" }];
    expect(libelleDuCredit(credit({ type: "auto", bien_id: "bien:0", libelle: "" }), maison, types)).toBe("Crédit auto");
    // Un type « autre » (crédit né d'un bien sans type) reste immobilier : le bien décide.
    expect(libelleDuCredit(credit({ type: "autre", bien_id: "bien:0" }), maison)).toBe("Prêt résidence principale · Maison");
  });

  it("aucun tiret long ni demi-cadratin dans un libellé généré", () => {
    const genere = libelleDuCredit(credit({ bien_id: "bien:0" }), { type: "Résidence principale", description: "Maison" });
    expect(genere).not.toMatch(/[\u2013\u2014]/);
  });
});

describe("estCreditImmobilier", () => {
  it("un bien rattaché ou un type immobilier", () => {
    expect(estCreditImmobilier(credit({ type: "autre", bien_id: "bien:0" }))).toBe(true);
    expect(estCreditImmobilier(credit({ type: "immo_rp", bien_id: "bien:0" }))).toBe(true);
    expect(estCreditImmobilier(credit({ type: "relais", bien_id: null }))).toBe(true);
    expect(estCreditImmobilier(credit({ type: "auto", bien_id: null }))).toBe(false);
  });

  it("un type non immobilier (consommation, auto, travaux, étudiant, professionnel) ne le devient pas par son bien", () => {
    for (const type of ["consommation", "auto", "travaux", "pret_etudiant", "professionnel"]) {
      expect(estCreditImmobilier(credit({ type, bien_id: "bien:0" }))).toBe(false);
    }
  });
});

describe("libellesDesCredits : deux crédits immobiliers du même bien se distinguent", () => {
  const maison = { type: "Résidence principale", description: "Maison" };
  const bienDe = (c: Credit) => (c.bien_id === "bien:0" ? maison : undefined);

  it("le PTZ s'appelle « PTZ · nom du bien », à côté du prêt principal", () => {
    const noms = libellesDesCredits([
      credit({ id: "a", bien_id: "bien:0", nature: "amortissable" }),
      credit({ id: "b", bien_id: "bien:0", nature: "ptz" }),
    ], bienDe);
    expect(noms).toEqual({ a: "Prêt résidence principale · Maison", b: "PTZ · Maison" });
  });

  it("même nature : un numéro, dans l'ordre de la liste", () => {
    const noms = libellesDesCredits([
      credit({ id: "a", bien_id: "bien:0" }),
      credit({ id: "b", bien_id: "bien:0" }),
      credit({ id: "c", bien_id: "bien:0", nature: "in_fine" }),
    ], bienDe);
    expect(noms).toEqual({
      a: "Prêt résidence principale · Maison (1)",
      b: "Prêt résidence principale · Maison (2)",
      c: "Prêt résidence principale · Maison (in fine)",
    });
  });

  it("un prêt relais ne répète pas « (relais) »", () => {
    const noms = libellesDesCredits([
      credit({ id: "a", type: "relais", bien_id: "bien:0", nature: "relais" }),
      credit({ id: "b", type: "relais", bien_id: "bien:0", nature: "relais" }),
    ], bienDe);
    expect(noms).toEqual({ a: "Prêt relais · Maison (1)", b: "Prêt relais · Maison (2)" });
  });

  it("un crédit seul sur son bien, et les libellés libres, ne changent pas", () => {
    const noms = libellesDesCredits([
      credit({ id: "a", bien_id: "bien:0", nature: "ptz" }),
      credit({ id: "v1", type: "auto", libelle: "Voiture" }),
      credit({ id: "v2", type: "auto", libelle: "Voiture" }),
    ], bienDe);
    expect(noms).toEqual({ a: "PTZ · Maison", v1: "Voiture", v2: "Voiture" });
  });
});

describe("enregistrerCredit : seuls les champs modifiés dans la fenêtre s'écrivent", () => {
  it("un changement fait ailleurs pendant que la fenêtre était ouverte survit", () => {
    const avant = credit({ id: "a", preteur: "Banque Exemple", capital_restant_du: "100000" });
    const courant = { ...avant, capital_restant_du: "95000", commentaire: "Renégocié" };
    const apres = { ...avant, preteur: "CIC" };
    expect(enregistrerCredit([courant], avant, apres)).toEqual([{ ...courant, preteur: "CIC" }]);
  });

  it("un crédit neuf (sans « avant ») s'ajoute en entier", () => {
    const neuf = credit({ id: "n", preteur: "CIC" });
    expect(enregistrerCredit([credit({ id: "a" })], null, neuf)).toEqual([credit({ id: "a" }), neuf]);
  });

  it("un crédit supprimé ailleurs pendant l'édition ne revient pas", () => {
    const avant = credit({ id: "a" });
    expect(enregistrerCredit([credit({ id: "b" })], avant, { ...avant, preteur: "CIC" })).toEqual([credit({ id: "b" })]);
  });
});

describe("creditImmobilierDuBien : la section Crédit d'un bien ouvre son prêt, pas des travaux", () => {
  it("passe un crédit travaux rattaché au même bien", () => {
    const travaux = credit({ id: "t", type: "travaux", bien_id: "bien:0" });
    const pret = credit({ id: "p", type: "immo_rp", bien_id: "bien:0" });
    expect(creditImmobilierDuBien([travaux, pret], 0)?.id).toBe("p");
    expect(creditImmobilierDuBien([travaux], 0)).toBeUndefined();
    expect(creditImmobilierDuBien([pret], 1)).toBeUndefined();
  });
});

describe("repriseDuCreditRestant : le crédit restant d'avant d'un bien préremplit la fenêtre", () => {
  it("le capital restant dû reprend `creditRestant`", () => {
    expect(repriseDuCreditRestant(credit({ capital_restant_du: "" }), "180 000").capital_restant_du).toBe("180 000");
  });

  it("un « 0 » ou un vide ne vaut pas un capital saisi", () => {
    expect(repriseDuCreditRestant(credit({ capital_restant_du: "" }), "0").capital_restant_du).toBe("");
    expect(repriseDuCreditRestant(credit({ capital_restant_du: "" }), undefined).capital_restant_du).toBe("");
  });
});
