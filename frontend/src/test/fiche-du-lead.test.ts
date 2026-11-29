/**
 * Un lead a sa fiche.
 *
 * « Je crée un foyer avec un lead qui s'appelle Tama, ça se met bien sur la
 * fiche de la première personne, mais quand je clique sur le bouton Tama
 * pour aller sur la fiche de la conjointe, ça me ramène sur l'onglet CRM
 * Prospection, comme si la fiche n'avait pas été créée. »
 *
 * La cause : `cheminFiche` ne connaissait que `prospect` et `client`, et
 * tout autre statut retombait sur l'onglet des leads. Or un FOYER est un
 * ménage, pas une étape de pipe : dès qu'un lead en est membre, le bilan
 * lui est commun et sa fiche doit s'ouvrir.
 */
import { describe, expect, it } from "vitest";
import { cheminFiche, cheminFicheDepuis } from "@/lib/chemins";

describe("Le chemin de la fiche d'une personne", () => {
  it("les TROIS statuts ouvrent une fiche, lead compris", () => {
    expect(cheminFiche("lead", "p1")).toBe("/lead/p1/fiche");
    expect(cheminFiche("prospect", "p1")).toBe("/prospect/p1/fiche");
    expect(cheminFiche("client", "p1")).toBe("/prospect/p1/fiche");
  });

  it("le lead emporte sa provenance comme les autres", () => {
    /** Sans elle, son bouton retour retomberait sur un pas d'historique,
     *  donc sur la fiche du conjoint d'où l'on vient. */
    expect(cheminFicheDepuis("lead", "p1", "prospects"))
      .toBe("/lead/p1/fiche?retour=prospects");
    expect(cheminFicheDepuis("lead", "p1", "leads"))
      .toBe("/lead/p1/fiche?retour=leads");
  });

  it("une personne MORALE garde sa fiche société, quel que soit son statut", () => {
    expect(cheminFiche("lead", "s1", "morale")).toBe("/societe/s1/fiche");
  });

  it("un statut vide ou inconnu ne fabrique PAS d'adresse", () => {
    /** Une réponse tronquée ou la donnée d'un back plus récent ne doit pas
     *  devenir une navigation : le repli reste l'onglet des leads. */
    expect(cheminFiche("", "p1")).toBe("/crm?tab=leads");
    expect(cheminFiche("archive", "p1")).toBe("/crm?tab=leads");
  });
});
