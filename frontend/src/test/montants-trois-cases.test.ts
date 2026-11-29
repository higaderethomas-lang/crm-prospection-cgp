/**
 * Les montants du bilan en TROIS cases.
 *
 * Patrimoine financier, liquidités / comptes courants et effort d'épargne
 * mensuel : trois cases lorsqu'il y a un foyer, une par membre et une
 * commune.
 *
 * Ce que ces tests tiennent, dans l'ordre du risque :
 * 1. **aucune fiche de production ne perd sa valeur** : la case commune
 *    garde le nom historique, et le montant d'une fiche d'avant atterrit
 *    dans la case que son attribution désigne ;
 * 2. **l'ambiguïté va au commun**, jamais chez un conjoint au hasard ;
 * 3. les totaux SOMMENT les trois cases : un lecteur resté sur le scalaire
 *    afficherait la seule part commune sans rien dire ;
 * 4. une fiche déjà enregistrée dans la nouvelle forme n'est jamais
 *    repositionnée une seconde fois.
 */
import { describe, expect, it } from "vitest";

import {
  casesDuMontant, defaultFiche, defaultPersonne, ficheDepuisDonnees,
  fusionnerFiche, montantRenseigne, projeterMontantsHerites, sommeDesCases,
} from "@/pages/FicheClient";
import { resumeBilanConserve } from "@/components/crm/BilanConserveCard";

/* Roster fictif fermé : Pierre et Gisèle Weber. */
const pierre = { ...defaultPersonne, civilite: "M." as const, nom: "Weber", prenom: "Pierre" };
const gisele = { ...defaultPersonne, civilite: "Mme" as const, nom: "Weber", prenom: "Gisèle" };

const resumeVide = {
  telephone: null, email: null, ville: null, code_postal: null,
  profession: null, notes_objectifs: null, date_naissance: null,
  conseiller_id: null,
};

describe("casesDuMontant", () => {
  it("la case commune garde le nom historique, les deux autres s'ajoutent", () => {
    /** C'est ce qui fait qu'aucune fiche n'est réécrite, qu'aucune migration
     *  du JSONB n'est nécessaire, et qu'un lecteur d'avant continue de lire
     *  quelque chose de juste plutôt que rien. */
    expect(casesDuMontant("liquidites")).toEqual([
      "liquiditesPersonne1", "liquiditesPersonne2", "liquidites",
    ]);
    expect(casesDuMontant("pensionsAlimentaires")).toEqual([
      "pensionsAlimentairesPersonne1",
      "pensionsAlimentairesPersonne2",
      "pensionsAlimentaires",
    ]);
  });
});

describe("où atterrit le montant d'une fiche d'avant les trois cases", () => {
  it("attribué à un membre : dans SA case, jamais dans la commune", () => {
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      liquidites: "40000", liquiditesAttribution: "personne2",
    });
    expect(fiche.liquiditesPersonne2).toBe("40000");
    expect(fiche.liquiditesPersonne1).toBe("");
    expect(fiche.liquidites).toBe("");
  });

  it("attribution héritée que la civilité tranche : dans la case du bon membre", () => {
    /** `Monsieur` / `Madame` restent lues pour toujours. Deux
     *  civilités connues et différentes : la traduction est certaine. */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      taxeFonciere: "2400", taxeFonciereAttribution: "Madame",
    });
    expect(fiche.taxeFoncierePersonne2).toBe("2400");
    expect(fiche.taxeFonciere).toBe("");
  });

  it("attribution héritée AMBIGUË : la case commune, jamais un conjoint au hasard", () => {
    /** Deux conjoints de même civilité : « Monsieur » ne désigne plus
     *  personne. Envoyer un patrimoine chez le mauvais conjoint est une
     *  faute que personne ne verrait passer ; le commun n'affirme rien de
     *  faux. */
    const bastien = { ...defaultPersonne, civilite: "M." as const, prenom: "Bastien", nom: "Garnier" };
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: bastien,
      liquidites: "40000", liquiditesAttribution: "Monsieur",
    });
    expect(fiche.liquidites).toBe("40000");
    expect(fiche.liquiditesPersonne1).toBe("");
    expect(fiche.liquiditesPersonne2).toBe("");
  });

  it("attribution « Commun » ou absente : la case commune", () => {
    const commun = ficheDepuisDonnees({
      liquidites: "40000", liquiditesAttribution: "Commun",
    });
    expect(commun.liquidites).toBe("40000");
    // L'effort d'épargne n'a jamais porté d'attribution : rien à trancher,
    // son montant d'hier reste commun.
    const effort = ficheDepuisDonnees({ effortEpargneMensuel: "600" });
    expect(effort.effortEpargneMensuel).toBe("600");
    expect(effort.effortEpargneMensuelPersonne1).toBe("");
  });

  it("la valorisation de société est sortie des trois cases", () => {
    /** Le patrimoine professionnel est une LISTE de
     *  sociétés, une ligne par entreprise avec son attribution. Ses trois
     *  cases ne sont plus des cases : elles se convertissent en ligne
     *  (`projeterSocietes`, testé dans societes-patrimoine.test.ts). */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      detientSociete: true, valorisationSociete: "250000",
      societeAttribution: "personne1",
    });
    expect(fiche.valorisationSocietePersonne1).toBe("");
    expect(fiche.societes).toEqual([
      { nom: "", forme: "", valorisation: "250000", parts: "", attribution: "personne1" },
    ]);
  });

  it("la fiscalité ne se repositionne pas : elle garde UNE case", () => {
    /** Un couple marié ou pacsé fait une déclaration. */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      impotRevenu: "9000", impotRevenuAttribution: "personne1",
      revenuFiscalReference: "80000", ifiMontant: "3000",
    });
    expect(fiche.impotRevenu).toBe("9000");
    expect(fiche.impotRevenuAttribution).toBe("personne1");
    expect(fiche.revenuFiscalReference).toBe("80000");
    expect(fiche.ifiMontant).toBe("3000");
  });

  it("la civilité pré-remplie depuis le CRM tranche l'attribution héritée", () => {
    /** L'ordre compte : le repositionnement se joue APRÈS le
     *  pré-remplissage. Avant lui, « Monsieur » se lirait comme ambigu sur
     *  une fiche dont le bilan n'a pas encore sa civilité, et le montant
     *  resterait dans la case commune d'une fiche qui nomme son
     *  propriétaire. */
    const fiche = fusionnerFiche(
      {
        personne2: gisele,
        liquidites: "40000", liquiditesAttribution: "Monsieur",
      },
      { nom: "Weber", prenom: "Pierre", civilite: "M.", ...resumeVide },
    );
    expect(fiche.liquiditesPersonne1).toBe("40000");
    expect(fiche.liquidites).toBe("");
  });
});

describe("une fiche déjà enregistrée en trois cases ne bouge plus", () => {
  it("la présence de la clé de membre suffit, même vide", () => {
    /** Le front envoie la forme complète de `FicheData` : les trois cases
     *  sont là, fussent-elles vides. Sans ce test de PRÉSENCE, une part
     *  commune volontairement laissée sur une fiche déjà répartie repartirait
     *  chez un membre à chaque ouverture. */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      liquidites: "10000",
      liquiditesPersonne1: "", liquiditesPersonne2: "",
      liquiditesAttribution: "personne1",
    });
    expect(fiche.liquidites).toBe("10000");
    expect(fiche.liquiditesPersonne1).toBe("");
  });

  it("rejouer le repositionnement ne déplace rien une seconde fois", () => {
    const donnees = {
      personne1: pierre, personne2: gisele,
      liquidites: "40000", liquiditesAttribution: "personne1" as const,
    };
    const fiche = ficheDepuisDonnees(donnees);
    projeterMontantsHerites(donnees, fiche);
    expect(fiche.liquiditesPersonne1).toBe("40000");
    expect(fiche.liquiditesPersonne2).toBe("");
    expect(fiche.liquidites).toBe("");
  });
});

describe("sommeDesCases : le total, partout", () => {
  it("somme les trois cases", () => {
    const fiche = {
      ...defaultFiche,
      liquidites: "1000", liquiditesPersonne1: "2 000", liquiditesPersonne2: "3000",
    };
    expect(sommeDesCases(fiche, "liquidites")).toBe(6000);
  });

  it("un champ à une seule case reste lu tel quel", () => {
    expect(sommeDesCases({ ...defaultFiche, impotRevenu: "9000" }, "impotRevenu")).toBe(9000);
  });

  it("le repositionnement est à SOMME CONSTANTE", () => {
    /** C'est la propriété qui rend inutile toute reprise de données : les
     *  tuiles, le bilan conservé et les totaux de la fiche lisent le même
     *  chiffre avant et après. */
    const donnees = {
      personne1: pierre, personne2: gisele,
      liquidites: "40000", liquiditesAttribution: "personne2" as const,
    };
    const avant = sommeDesCases({ ...defaultFiche, ...donnees }, "liquidites");
    expect(sommeDesCases(ficheDepuisDonnees(donnees), "liquidites")).toBe(avant);
  });

  it("montantRenseigne : vrai dès qu'une case porte quelque chose", () => {
    expect(montantRenseigne(defaultFiche, "liquidites")).toBe(false);
    expect(
      montantRenseigne({ ...defaultFiche, liquiditesPersonne2: "500" }, "liquidites"),
    ).toBe(true);
  });
});

describe("le bilan conservé somme lui aussi les trois cases", () => {
  it("un bilan réparti n'affiche pas que sa part commune", () => {
    const lignes = resumeBilanConserve({
      liquidites: "1000",
      liquiditesPersonne1: "4000",
      valorisationSocietePersonne2: "250000",
      pensionsAlimentairesPersonne1: "6000",
      autresCharges: "1200",
    });
    const montant = (libelle: string) =>
      lignes.find((ligne) => ligne.libelle === libelle)?.montant;
    expect(montant("Patrimoine financier")).toBe(5000);
    expect(montant("Société")).toBe(250000);
    expect(montant("Charges annuelles")).toBe(7200);
  });

  it("les dons d'avant ne comptent plus dans ses charges annuelles", () => {
    const lignes = resumeBilanConserve({ loyerCharges: "6000", salariesDomicile: "2000", donsAssociations: "1200" });
    expect(lignes.find((l) => l.libelle === "Charges annuelles")?.montant).toBe(8000);
  });

  it("un bilan d'avant les trois cases se lit à l'identique", () => {
    const lignes = resumeBilanConserve({ liquidites: "5000" });
    expect(lignes.find((l) => l.libelle === "Patrimoine financier")?.montant).toBe(5000);
  });
});
