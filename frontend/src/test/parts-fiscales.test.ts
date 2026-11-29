import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import {
  formaterParts, partsDeBaseDuFoyer, partsFiscales, partsRetenuesDeLaFiche, plafonnementDuQuotient,
  type FichePourParts,
} from "@/lib/parts-fiscales";

const enfant = (extra: Record<string, unknown> = {}) => ({ prenom: "A", anneeNaissance: "2015", aCharge: true, lien: "enfant" as const, ...extra });

/* Le bilan imprimé recalcule les parts que
   l'écran montre, avec la même règle (`bilan_fiscalite.parts_retenues`) ; le
   corpus commun les tient d'accord (`backend/tests/test_bilan_fiscalite.py`). */
const CORPUS_PARTS = (JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
) as { parts_fiscales: { cas: { nom: string; fiche: FichePourParts; parts: number }[] } }).parts_fiscales.cas;

describe("les parts retenues, mêmes à l'écran et au bilan imprimé (corpus)", () => {
  it.each(CORPUS_PARTS.map((c) => [c.nom, c] as const))("%s", (_nom, cas) => {
    expect(partsRetenuesDeLaFiche(cas.fiche)).toBe(cas.parts);
  });

  it("en foyer, le handicap du conjoint lu sur SA fiche l'emporte sur `personne2`", () => {
    const fiche: FichePourParts = { situationMatrimoniale: "Marié(e)", personne2: { handicap: false } };
    expect(partsRetenuesDeLaFiche(fiche, true)).toBe(2.5);
    expect(partsRetenuesDeLaFiche({ ...fiche, personne2: { handicap: true } }, false)).toBe(2);
  });
});

describe("le nombre de parts fiscales", () => {
  it("une part pour un célibataire, deux pour un couple marié ou pacsé", () => {
    expect(partsFiscales({ situation: "Célibataire", enfants: [], parentIsole: false })).toBe(1);
    expect(partsFiscales({ situation: "Marié(e)", enfants: [], parentIsole: false })).toBe(2);
    expect(partsFiscales({ situation: "Pacsé(e)", enfants: [], parentIsole: false })).toBe(2);
  });

  it("0,5 part pour chacun des deux premiers enfants, une part dès le troisième", () => {
    const base = { situation: "Marié(e)", parentIsole: false };
    expect(partsFiscales({ ...base, enfants: [enfant()] })).toBe(2.5);
    expect(partsFiscales({ ...base, enfants: [enfant(), enfant()] })).toBe(3);
    expect(partsFiscales({ ...base, enfants: [enfant(), enfant(), enfant()] })).toBe(4);
  });

  it("la garde alternée vaut la moitié", () => {
    const base = { situation: "Divorcé(e)", parentIsole: false };
    expect(partsFiscales({ ...base, enfants: [enfant({ gardeAlternee: true })] })).toBe(1.25);
    expect(partsFiscales({ ...base, enfants: [enfant(), enfant(), enfant({ gardeAlternee: true })] })).toBe(2.5);
  });

  it("le parent isolé ajoute 0,5 part, seul et avec un enfant à charge", () => {
    expect(partsFiscales({ situation: "Célibataire", enfants: [enfant()], parentIsole: true })).toBe(2);
    expect(partsFiscales({ situation: "Célibataire", enfants: [], parentIsole: true })).toBe(1);
    expect(partsFiscales({ situation: "Marié(e)", enfants: [enfant()], parentIsole: true })).toBe(2.5);
  });

  it("ignore les personnes non à charge et les autres proches", () => {
    expect(partsFiscales({ situation: "Célibataire", enfants: [enfant({ aCharge: false }), enfant({ lien: "autre" })], parentIsole: false })).toBe(1);
  });

  it("s'écrit avec une virgule, sans zéro inutile", () => {
    expect(formaterParts(2.5)).toBe("2,5");
    expect(formaterParts(3)).toBe("3");
    expect(formaterParts(1.25)).toBe("1,25");
  });

  /* Veuf avec enfants et invalidité se
     calculent seuls. */
  it("veuf(ve) avec enfant à charge : deux parts de base, plus l'enfant", () => {
    expect(partsFiscales({ situation: "Veuf(ve)", enfants: [enfant()], parentIsole: false })).toBe(2.5);
    expect(partsFiscales({ situation: "Veuf(ve)", enfants: [enfant(), enfant()], parentIsole: false })).toBe(3);
  });

  it("veuf(ve) sans enfant à charge : une part, comme un célibataire", () => {
    expect(partsFiscales({ situation: "Veuf(ve)", enfants: [], parentIsole: false })).toBe(1);
    expect(partsFiscales({ situation: "Veuf(ve)", enfants: [enfant({ aCharge: false })], parentIsole: false })).toBe(1);
  });

  it("veuf(ve) : la majoration de parent isolé ne s'ajoute pas (déjà deux parts)", () => {
    expect(partsFiscales({ situation: "Veuf(ve)", enfants: [enfant()], parentIsole: true })).toBe(2.5);
  });

  it("la case handicap d'un déclarant ajoute une demi-part, automatiquement", () => {
    expect(partsFiscales({ situation: "Célibataire", enfants: [], parentIsole: false, declarantsHandicapes: 1 })).toBe(1.5);
    expect(partsFiscales({ situation: "Marié(e)", enfants: [], parentIsole: false, declarantsHandicapes: 2 })).toBe(3);
  });

  it("un enfant à charge handicapé ajoute une demi-part", () => {
    expect(partsFiscales({ situation: "Marié(e)", enfants: [enfant({ handicap: true })], parentIsole: false })).toBe(3);
    expect(partsFiscales({ situation: "Marié(e)", enfants: [enfant({ handicap: true, aCharge: false })], parentIsole: false })).toBe(2);
  });

  it("l'ancien combattant n'est pas géré (cas jamais rencontré)", () => {
    expect(partsFiscales({ situation: "Célibataire", enfants: [], parentIsole: false })).toBe(1);
  });
});

describe("une situation saisie avec des espaces se lit comme les plafonds N2", () => {
  it("« Pacsé(e) » entouré d'espaces : deux parts, deux parts de base (une avant)", () => {
    expect(partsFiscales({ situation: " Pacsé(e) ", enfants: [], parentIsole: false })).toBe(2);
    expect(partsDeBaseDuFoyer({ situation: " Pacsé(e) ", enfants: [], parts: 2 })).toBe(2);
  });

  it("« Veuf(ve) » suivi d'un espace, un enfant à charge : 2,5 parts (1,5 avant), plafond du veuf compris", () => {
    const enfants = [{ aCharge: true }];
    expect(partsFiscales({ situation: "Veuf(ve) ", enfants, parentIsole: false })).toBe(2.5);
    const plafond = plafonnementDuQuotient(
      { situation: "Veuf(ve) ", enfants, parentIsole: false, parts: 2.5 },
      { demi_part_euros: 1807, veuf_euros: 1000 },
    );
    // 1,5 part au-delà de la part de base : 3 x 1 807, plus la part du veuf.
    expect(plafond).toEqual({ partsDeBase: 1, plafond: 3 * 1807 + 1000 });
  });
});
