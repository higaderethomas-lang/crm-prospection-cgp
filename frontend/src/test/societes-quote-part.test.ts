/**
 * Zone « sociétés ».
 *
 * Valeurs attendues calculées à la main depuis les règles écrites
 * (`lib/groupe-societes`, `components/societe/donnees`, et leurs jumelles
 * serveur `societes_fiche`, `donnees_bilan._quote_part_societe`). Un test
 * rouge ici est un constat.
 *
 * Roster fictif : Paul Lefort, Wilfrid Bouvier, Clarisse Meunier.
 */
import { describe, expect, it } from "vitest";

import {
  detenteursPossibles, detentionsDe, detientEnAmont, ordreSyntheseRangs,
  partsDirectes, partsTotales, profondeurDe, quotePartSociete, racinesDe,
  type RacineDetention,
} from "@/lib/groupe-societes";
import { montantEnNombre } from "@/lib/formats";
import { nomDesDetenteurs, parseNum } from "@/components/societe/donnees";
import { libelleFoyer, societeVierge, statutSocialCourt, typeDeRevenu, type SocietePro } from "@/pages/FicheClient";

function societe(surcharge: Partial<SocietePro> = {}): SocietePro {
  return { ...societeVierge(), ...surcharge };
}

/* ── 1. La quote-part, mêmes cas que le serveur ─────────────────────────── */

describe("quote-part : mêmes chiffres que le bilan imprimé", () => {
  const cas: [string, Partial<SocietePro>, number][] = [
    ["33,333 % de 3 M", { valorisation: "3 000 000", parts: "33,333" }, 999_990],
    ["12,345 % de 10 M", { valorisation: "10 000 000", parts: "12,345" }, 1_234_500],
    ["0,125 % de 8 M", { valorisation: "8 000 000", parts: "0,125" }, 10_000],
    ["-10 % : entière", { valorisation: "800 000", parts: "-10" }, 800_000],
    ["deux directs 30 + 20", { valorisation: "1 000 000", parts: "30", autresDetenteurs: [{ detenuPar: "", parts: "20" }] }, 500_000],
    ["deux directs 60 + 50 : 110, entière", { valorisation: "1 000 000", parts: "60", autresDetenteurs: [{ detenuPar: "", parts: "50" }] }, 1_000_000],
    ["direct -20 + direct 70 : 50", { valorisation: "1 000 000", parts: "-20", autresDetenteurs: [{ detenuPar: "", parts: "70" }] }, 500_000],
    ["holding 95 + direct 4,999", { valorisation: "1 000 000", parts: "95", detenuPar: "h", autresDetenteurs: [{ detenuPar: "", parts: "4,999" }] }, 49_990],
    ["valorisation 1.234.567,89 à 50 %", { valorisation: "1.234.567,89", parts: "50" }, 617_283.945],
    ["rattachée « 0 »", { valorisation: "1 000 000", parts: "0", societeFicheId: "f1" }, 0],
    ["rattachée 25 % mais via holding", { valorisation: "1 000 000", parts: "25", detenuPar: "h", societeFicheId: "f1" }, 0],
    /* La notation scientifique ne se lit pas au serveur (`part_saisie` passe
       par `depuis_saisie`, qui la vaut 0, donc la société entière) ; elle ne
       se lit plus pour un montant à l'écran (`montantEnNombre`). La part
       passait par `Number()`, qui lisait « 1e1 » 10 ; elle suit désormais la règle du serveur. */
    ["« 1e1 » : comme le serveur, part illisible, entière", { valorisation: "1 000 000", parts: "1e1" }, 1_000_000],
    ["« 0x14 » : comme le serveur, part illisible, entière", { valorisation: "1 000 000", parts: "0x14" }, 1_000_000],
  ];
  it.each(cas)("%s", (_nom, surcharge, attendu) => {
    expect(quotePartSociete(societe(surcharge))).toBeCloseTo(attendu, 2);
  });
});

describe("parts directes et totales, liens multiples", () => {
  const cas: [string, Partial<SocietePro>, number | null, number | null][] = [
    ["un lien direct vide", { parts: "" }, 0, null],
    ["un lien direct 40", { parts: "40" }, 40, 40],
    ["holding 70 + direct 30", { parts: "70", detenuPar: "h", autresDetenteurs: [{ detenuPar: "", parts: "30" }] }, 30, 100],
    ["deux holdings 50 + 50", { parts: "50", detenuPar: "h1", autresDetenteurs: [{ detenuPar: "h2", parts: "50" }] }, null, 100],
    ["trois liens dont un vide", { parts: "33,5", autresDetenteurs: [{ detenuPar: "", parts: "" }, { detenuPar: "h", parts: "10" }] }, 33.5, 43.5],
    ["« 12,5 % » avec signe", { parts: "12,5 %" }, 12.5, 12.5],
    ["texte libre « abc »", { parts: "abc" }, 0, 0],
  ];
  it.each(cas)("%s", (_nom, surcharge, directes, totales) => {
    const s = societe(surcharge);
    if (directes === null) expect(partsDirectes(s)).toBeNull();
    else expect(partsDirectes(s)).toBeCloseTo(directes, 6);
    if (totales === null) expect(partsTotales(s)).toBeNull();
    else expect(partsTotales(s)).toBeCloseTo(totales, 6);
  });
});

describe("groupe à plusieurs étages", () => {
  const h = societe({ id: "h", nom: "Meunier Holding", nature: "holding", parts: "100", valorisation: "1 000 000" });
  const f = societe({ id: "f", nom: "Meunier Industrie", parts: "60", detenuPar: "h", valorisation: "600 000" });
  const sf = societe({ id: "sf", nom: "Meunier Logistique", parts: "80", detenuPar: "f", valorisation: "300 000" });
  const pf = societe({
    id: "pf", nom: "Meunier Immobilier", parts: "95", detenuPar: "sf", valorisation: "400 000",
    autresDetenteurs: [{ detenuPar: "", parts: "5" }],
  });
  const groupe = [pf, sf, f, h];

  it("profondeurs 0, 1, 2, 3", () => {
    expect([h, f, sf, pf].map((s) => profondeurDe(groupe, s))).toEqual([0, 1, 2, 3]);
  });
  it("total du foyer : la holding + 5 % de la petite-fille", () => {
    const total = groupe.reduce((t, s) => t + quotePartSociete(s), 0);
    expect(total).toBeCloseTo(1_000_000 + 20_000, 2);
  });
  it("la tête ne peut pas être détenue par une descendante", () => {
    const possibles = detenteursPossibles(groupe, groupe.indexOf(h)).map((s) => s.id);
    expect(possibles).toEqual([]);
  });
  it("la petite-fille peut être détenue par toutes les autres", () => {
    const possibles = detenteursPossibles(groupe, groupe.indexOf(pf)).map((s) => s.id);
    expect(possibles.sort()).toEqual(["f", "h", "sf"]);
  });
  /* `detientEnAmont(candidat, cible)` remonte depuis `candidat` : vrai quand
     `cible` est en amont, c'est-à-dire quand `candidat` DESCEND de `cible`. */
  it("la petite-fille descend de la holding par la chaîne, pas l'inverse", () => {
    expect(detientEnAmont(groupe, pf, h)).toBe(true);
    expect(detientEnAmont(groupe, h, pf)).toBe(false);
  });
  it("synthèse : holding d'abord, puis l'ordre de saisie", () => {
    expect(ordreSyntheseRangs(groupe)).toEqual([3, 0, 1, 2]);
  });
  it("deux holdings gardent leur ordre de saisie", () => {
    const h2 = societe({ id: "h2", nature: "holding" });
    expect(ordreSyntheseRangs([f, h2, sf, h])).toEqual([1, 3, 0, 2]);
  });
  it("les liens de la petite-fille, principal en tête", () => {
    expect(detentionsDe(pf)).toEqual([{ detenuPar: "sf", parts: "95" }, { detenuPar: "", parts: "5" }]);
  });
  it("une fille tenue par deux holdings des deux époux se dessine sous la plus profonde", () => {
    const h1 = societe({ id: "h1", nature: "holding", parts: "100" });
    const hp = societe({ id: "hp", nature: "holding", parts: "100", detenuPar: "h1" });
    const fille = societe({ id: "x", parts: "50", detenuPar: "h1", autresDetenteurs: [{ detenuPar: "hp", parts: "50" }] });
    expect(profondeurDe([h1, hp, fille], fille)).toBe(2);
    expect(quotePartSociete(fille)).toBe(0);
  });
});

describe("racines de détention : membres d'abord, foyer en dernier", () => {
  it("trie par rang et dédoublonne", () => {
    const racines: Record<string, RacineDetention> = {
      a: { cle: "personne2", libelle: "Gisèle WEBER", foyer: false, rang: 1 },
      b: { cle: "foyer", libelle: "Pierre et Gisèle WEBER", foyer: true, rang: 2 },
      c: { cle: "personne1", libelle: "Pierre WEBER", foyer: false, rang: 0 },
    };
    const liste = [
      societe({ id: "1", attribution: "a" as SocietePro["attribution"] }),
      societe({ id: "2", attribution: "b" as SocietePro["attribution"] }),
      societe({ id: "3", attribution: "c" as SocietePro["attribution"] }),
      societe({ id: "4", attribution: "a" as SocietePro["attribution"] }),
    ];
    const resultat = racinesDe(liste, (s) => racines[s.attribution as string]);
    expect(resultat.map((r) => r.cle)).toEqual(["personne1", "personne2", "foyer"]);
  });
});

describe("statut et type de revenu du dirigeant", () => {
  const cas: [string, string, string][] = [
    ["TNS", "TNS", "Rémunération de gérance"],
    ["Assimilé salarié", "Assimilé salarié", "Salaire de mandataire"],
    ["Facturation", "Facturation", "Montant facturé"],
    ["Aucun", "Aucun", "Aucun revenu"],
    ["TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)", "TNS", "Rémunération de gérance"],
    ["", "", ""],
    ["Salarié", "", ""],
  ];
  it.each(cas)("« %s »", (statut, court, type) => {
    expect(statutSocialCourt(statut)).toBe(court);
    expect(typeDeRevenu(statut)).toBe(type);
  });
});

/* ── 2. Les montants de la fiche société ─────────────────────────────────── */

/* La trésorerie, les dettes et l'excédent déduit de la fiche société
   (`BilanEntreprise`) s'additionnent avec `parseNum` de
   `components/societe/donnees`, et non avec le lecteur des montants du
   produit (`montantEnNombre`). Le champ de saisie (`ChampMontant`) stocke
   pourtant la décimale à la française : « 1234,56 ». */
describe("fiche société : un montant saisi se lit comme partout ailleurs", () => {
  const cas: [string, number][] = [
    ["1234,56", 1234.56],
    ["250000,90", 250000.9],
    ["0,60", 0.6],
    ["1 200 000", 1_200_000],
    ["85000", 85_000],
    ["", 0],
  ];
  it.each(cas)("« %s »", (saisie, attendu) => {
    expect(parseNum(saisie)).toBeCloseTo(attendu, 2);
    expect(parseNum(saisie)).toBeCloseTo(montantEnNombre(saisie), 2);
  });

  it("deux supports à 100,60 € font 201,20 €, pas 200 €", () => {
    const total = ["100,60", "100,60"].reduce((t, m) => t + parseNum(m), 0);
    expect(total).toBeCloseTo(201.2, 2);
  });

  it("excédent déduit : 250 000,90 de trésorerie moins 50 000,40 de matelas", () => {
    expect(parseNum("250000,90") - parseNum("50000,40")).toBeCloseTo(200_000.5, 2);
  });
});

/* ── 3. La fiche société et la racine foyer, comme le document ──────────── */

describe("fiche société : « Détenue par » nomme tous les liens", () => {
  const lignes = [{ id: "h", nom: "Lefort Holding" }];
  it("un seul lien vers une holding : son nom", () => {
    expect(nomDesDetenteurs({ parts: "100", detenuPar: "h" }, lignes)).toBe("Lefort Holding");
  });
  it("un seul lien direct : rien (la ligne se tait)", () => {
    expect(nomDesDetenteurs({ parts: "100", detenuPar: "" }, lignes)).toBe("");
  });
  it("holding 95 + direct 5 : les deux liens et leur part", () => {
    expect(nomDesDetenteurs(
      { parts: "95", detenuPar: "h", autresDetenteurs: [{ detenuPar: "", parts: "5" }] }, lignes,
    )).toBe("Lefort Holding 95 % · En direct 5 %");
  });
});

describe("racine « foyer » : le libellé du document", () => {
  it("même nom : « Pierre et Gisèle WEBER », porteur en tête", () => {
    expect(libelleFoyer([{ prenom: "Pierre", nom: "Weber" }, { prenom: "Gisèle", nom: "Weber" }]))
      .toBe("Pierre et Gisèle WEBER");
  });
  it("noms différents : les deux noms complets", () => {
    expect(libelleFoyer([{ prenom: "Paul", nom: "Lefort" }, { prenom: "Gisèle", nom: "Weber" }]))
      .toBe("Paul LEFORT et Gisèle WEBER");
  });
  it("un seul membre : son nom", () => {
    expect(libelleFoyer([{ prenom: "Walter", nom: "Meunier" }])).toBe("Walter MEUNIER");
  });
});
