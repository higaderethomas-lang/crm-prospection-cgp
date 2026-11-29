/**
 * La liste d'objectifs proposée
 * dépend du type de fiche, personne physique ou personne morale. « Autre »
 * (champ libre) reste offert par le tableau lui-même.
 */
import { describe, expect, it } from "vitest";

import { OBJECTIFS_PERSONNE_MORALE, OBJECTIFS_PERSONNE_PHYSIQUE, reprendreObjectifs } from "@/lib/objectifs";
import { OBJECTIFS_ENTREPRISE } from "@/components/societe/donnees";

describe("les listes d'objectifs du cabinet", () => {
  it("personne physique : les dix objectifs, dans l'ordre", () => {
    expect(OBJECTIFS_PERSONNE_PHYSIQUE).toEqual([
      "Préparer sa retraite",
      "Réduire sa fiscalité",
      "Faire fructifier un capital",
      "Percevoir des revenus complémentaires",
      "Acquérir sa résidence principale ou secondaire",
      "Investir dans l'immobilier locatif",
      "Protéger sa famille",
      "Préparer la transmission de son patrimoine",
      "Financer un projet",
      "Diversifier son patrimoine",
    ]);
  });

  it("personne morale : les huit objectifs, dans l'ordre", () => {
    expect(OBJECTIFS_PERSONNE_MORALE).toEqual([
      // « le premier sujet business sur les sociétés ».
      "Placement de trésorerie",
      "Optimiser la fiscalité de la société",
      "Optimiser la rémunération du dirigeant",
      "Protéger l'entreprise",
      "Investir dans l'immobilier professionnel",
      "Structurer le patrimoine professionnel",
      "Préparer la cession ou la transmission de l'entreprise",
      "Réinvestir le produit d'une cession",
    ]);
  });

  it("la fiche société propose la liste des personnes morales", () => {
    expect(OBJECTIFS_ENTREPRISE).toEqual(OBJECTIFS_PERSONNE_MORALE);
  });

  it("une ligne d'avant se relit sous son ancien libellé, sans rien perdre", () => {
    expect(reprendreObjectifs([
      { id: "o1", libelle: "Placer la trésorerie disponible", horizon: "Court terme (< 3 ans)", montant: "80000" },
      "Placer la trésorerie disponible",
    ])).toEqual([
      { id: "o1", libelle: "Placement de trésorerie", horizon: "Court terme (< 3 ans)", montant: "80000" },
      { id: "legacy:1", libelle: "Placement de trésorerie", horizon: "", montant: "" },
    ]);
  });

  it("« Autre » n'est pas dans la liste : le tableau l'offre en dernier", () => {
    expect(OBJECTIFS_PERSONNE_PHYSIQUE).not.toContain("Autre");
    expect(OBJECTIFS_PERSONNE_MORALE).not.toContain("Autre");
  });
});
