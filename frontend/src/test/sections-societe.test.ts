/**
 * Les sections de la fiche prospect SOCIÉTÉ.
 *
 * La fiche entreprise est une vraie fiche prospect, construite comme une
 * fiche personne physique : onglets à gauche, historique des rendez-vous,
 * journal, bilan entreprise, questionnaires dédiés. Pas un simple
 * formulaire à remplir.
 *
 * MIROIR EXPURGÉ de la fiche client, et le test tient l'expurgation : une
 * morale n'a ni état civil, ni foyer, ni questionnaire investisseur de
 * particulier : le premier oublié montrerait à un dirigeant le régime
 * matrimonial de sa holding.
 */
import { describe, expect, it } from "vitest";

import {
  SECTION_PAR_DEFAUT, sectionSocieteDepuisAncre, sectionsSociete,
} from "@/lib/sections-societe";

describe("Les sections de la fiche société", () => {
  it("ouvre sur Rendez-vous, jamais sur un formulaire", () => {
    expect(SECTION_PAR_DEFAUT).toBe("rendez-vous");
    expect(sectionsSociete[0].id).toBe("rendez-vous");
  });

  it("porte les onze entrées, dans l'ordre du menu", () => {
    /** L'onglet Questionnaires client est fusionné dans Dossier
     *  réglementaire, comme sur la fiche physique. Les bénéficiaires
     *  effectifs ont leur onglet, juste après les objectifs de l'opération,
     *  et non plus une place en tête de page hors du bloc à onglets. */
    expect(sectionsSociete.map((s) => s.id)).toEqual([
      "rendez-vous", "journal",
      /* ACTIFS ET PASSIFS : le bilan
         entreprise se découpe en situation financière, actifs, passifs. Les
         parties prenantes (ex-bénéficiaires effectifs) gardent leur place. */
      "societe-identite", "societe-bilan", "societe-actifs", "societe-passifs",
      "societe-objectifs", "societe-beneficiaires",
      /* LE LIEN DE DÉPÔT AVANT LA CONFORMITÉ CLIENT : l'ordre du parcours,
         on ouvre le lien, le client
         dépose, la conformité se compose de ce qu'il a rendu. */
      "lien-depot", "conformite-client",
      "drive",
    ]);
  });

  it("n'expose AUCUNE section de personne physique", () => {
    const ids = sectionsSociete.map((s) => s.id) as string[];
    for (const interdite of [
      "bilan-etat-civil", "bilan-patrimoine", "bilan-patrimoine-pro",
      "bilan-revenus", "bilan-fiscalite", "bilan-objectifs",
    ]) {
      expect(ids).not.toContain(interdite);
    }
  });

  it("groupe l'activité en tête", () => {
    expect(sectionsSociete[0].group).toBe("Activité");
    expect(sectionsSociete[1].group).toBe("Activité");
  });

  it("nomme les parties du bilan société", () => {
    const libelle = (id: string) => sectionsSociete.find((s) => s.id === id)?.label;
    expect(libelle("societe-beneficiaires")).toBe("Parties prenantes");
    expect(libelle("societe-actifs")).toBe("Actifs");
    expect(libelle("societe-passifs")).toBe("Passifs");
    expect(sectionSocieteDepuisAncre("#societe-actifs")).toBe("societe-actifs");
    expect(sectionSocieteDepuisAncre("#societe-passifs")).toBe("societe-passifs");
  });

  it("résout une ancre connue", () => {
    expect(sectionSocieteDepuisAncre("#journal")).toBe("journal");
    expect(sectionSocieteDepuisAncre("societe-bilan")).toBe("societe-bilan");
  });

  it("ne résout ni l'ancre vide ni l'ancre inconnue", () => {
    /** La fiche garde alors son onglet d'ouverture : une ancre qui ne
     *  désigne rien ne doit pas vider l'écran. */
    expect(sectionSocieteDepuisAncre("")).toBeNull();
    expect(sectionSocieteDepuisAncre("#bilan-etat-civil")).toBeNull();
  });
});
