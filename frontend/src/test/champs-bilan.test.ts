/**
 * Libellés français et section du bilan des champs
 * proposés par l'analyse des rendez-vous (clés FicheData en dot-path).
 */
import { describe, expect, it } from "vitest";

import { libelleChampBilan, sectionDuChampBilan, valeurLisible } from "@/lib/champs-bilan";
import { montantGroupe } from "@/lib/formats";

describe("libelleChampBilan", () => {
  it("compose le libellé des sous-champs de personne1 / personne2", () => {
    expect(libelleChampBilan("personne1.profession")).toBe("Profession (personne 1)");
    expect(libelleChampBilan("personne2.revenuAnnuel")).toBe("Revenu annuel brut (personne 2)");
  });

  /* La lecture d'une pièce d'identité propose les
     autres prénoms à part. Sans libellé, le bandeau affichait la clé brute. */
  it("nomme les autres prénoms proposés par une pièce d'identité", () => {
    expect(libelleChampBilan("personne1.autresPrenoms")).toBe(
      "Autres prénoms (personne 1)",
    );
    expect(sectionDuChampBilan("personne1.autresPrenoms")).toBe("etat-civil");
  });

  it("traduit les champs plats du bilan", () => {
    expect(libelleChampBilan("impotRevenu")).toBe("Impôt sur le revenu");
    expect(libelleChampBilan("tmi")).toBe("TMI");
    expect(libelleChampBilan("q1Risque")).toBe("Tolérance au risque (personne 1)");
    expect(libelleChampBilan("q2ExpPE")).toBe("Expérience private equity (personne 2)");
    expect(libelleChampBilan("esgImportance")).toBe("Importance des critères ESG");
  });

  it("repli : la clé brute pour un champ inconnu", () => {
    expect(libelleChampBilan("champInconnu")).toBe("champInconnu");
    expect(libelleChampBilan("personne1.champInconnu")).toBe("personne1.champInconnu");
  });
});

/* Les propositions servent les booléens en chaînes
   "true"/"false", l'écran dit Oui/Non. */
describe("valeurLisible", () => {
  it("traduit les booléens true/false en Oui/Non", () => {
    expect(valeurLisible("ifi", "true")).toBe("Oui");
    expect(valeurLisible("residencePrincipaleLocataire", "true")).toBe("Oui");
    expect(valeurLisible("q1ExpPEA", "true")).toBe("Oui");
    expect(valeurLisible("q2ExpPE", "false")).toBe("Non");
  });

  it("laisse tout le reste verbatim", () => {
    // Un montant se lit groupé, comme dans la case où il se corrigera.
    expect(valeurLisible("impotRevenu", "12000")).toBe(montantGroupe("12000"));
    expect(valeurLisible("personne1.revenuAnnuel", "100000")).toBe(
      montantGroupe("100000"),
    );
    // Une suite de chiffres qui n'est pas un montant reste intacte : un
    // téléphone groupé par milliers serait illisible.
    expect(valeurLisible("personne1.telephone", "0612345678")).toBe("0612345678");
    expect(valeurLisible("codePostal", "31000")).toBe("31000");
    expect(valeurLisible("personne1.profession", "true")).toBe("true");
  });
});

describe("sectionDuChampBilan", () => {
  it("route par la racine du dot-path", () => {
    expect(sectionDuChampBilan("personne1.profession")).toBe("etat-civil");
    expect(sectionDuChampBilan("personne2.email")).toBe("etat-civil");
    expect(sectionDuChampBilan("adresse")).toBe("etat-civil");
    // Le Kbis propose une LIGNE de société, pas des champs plats.
    expect(sectionDuChampBilan("societes")).toBe("patrimoine");
    expect(libelleChampBilan("societes")).toBe("Société");
    expect(sectionDuChampBilan("liquidites")).toBe("patrimoine");
    expect(sectionDuChampBilan("impotRevenu")).toBe("fiscalite");
    expect(sectionDuChampBilan("tmi")).toBe("fiscalite");
    expect(sectionDuChampBilan("objectifsPrecisions")).toBe("objectifs");
    expect(sectionDuChampBilan("q1Risque")).toBe("questionnaires");
    expect(sectionDuChampBilan("esgExclusions")).toBe("questionnaires");
    expect(sectionDuChampBilan("esgPrecisions")).toBe("questionnaires");
  });

  it("champ inconnu : null, il n'entre dans aucun bandeau", () => {
    expect(sectionDuChampBilan("champInconnu")).toBeNull();
    expect(sectionDuChampBilan("connaissanceClient")).toBeNull();
  });

  /* La table suit le REGISTRE du back
     (services/analyse_rdv/vocabulaires.py). Ces champs ne sont jamais
     proposables : retirés, ils retombent sur le repli « champ inconnu ». */
  it("les champs hors registre du back sont inconnus : ni libellé ni section", () => {
    const horsRegistre = [
      "enfants", "biensImmobiliers", "placementsFinanciers", "creditsEnCours",
      "liquiditesAttribution", "partsSociete", "notes",
      // Retiré des deux registres du back : la liste
      // de sociétés dit ce que la case à cocher disait.
      "detientSociete",
    ];
    for (const champ of horsRegistre) {
      expect(sectionDuChampBilan(champ)).toBeNull();
      expect(libelleChampBilan(champ)).toBe(champ);
    }
  });

  /* Ces deux champs manquaient à cette table : leur proposition s'affichait
     « personne1.numPiece », le dot-path brut, sous les yeux du conseiller.
     Un champ que le back PROPOSE doit avoir son libellé
     ici, sans quoi le repli le trahit sans rien dire. */
  it("les deux cases de la pièce d'identité portent leur nom", () => {
    expect(libelleChampBilan("personne1.pieceIdentite")).toBe(
      "Type de pièce d'identité (personne 1)",
    );
    expect(libelleChampBilan("personne2.numPiece")).toBe(
      "Numéro de la pièce d'identité (personne 2)",
    );
    expect(sectionDuChampBilan("personne1.numPiece")).toBe("etat-civil");
  });
});

/* La lecture des pièces déposées désigne ses champs par les
   COLONNES de `personne` (snake_case), pas par les clés FicheData. */
describe("champs proposés par la lecture des pièces", () => {
  const CHAMPS_PIECES = [
    "nom", "prenom", "date_naissance", "date_expiration",
    "adresse", "ville", "code_postal", "date_document",
  ];

  it("traduit les champs de la pièce d'identité et du justificatif", () => {
    expect(libelleChampBilan("nom")).toBe("Nom");
    expect(libelleChampBilan("prenom")).toBe("Prénom");
    expect(libelleChampBilan("date_naissance")).toBe("Date de naissance");
    expect(libelleChampBilan("date_expiration")).toBe("Expiration de la pièce");
    expect(libelleChampBilan("adresse")).toBe("Adresse");
    expect(libelleChampBilan("ville")).toBe("Ville");
    expect(libelleChampBilan("code_postal")).toBe("Code postal");
    expect(libelleChampBilan("date_document")).toBe("Date du document");
  });

  it("les route tous vers l'état civil, là où ils se corrigent", () => {
    for (const champ of CHAMPS_PIECES) {
      expect(sectionDuChampBilan(champ)).toBe("etat-civil");
    }
  });

  it("aucun champ des pièces ne reste en clé brute", () => {
    for (const champ of CHAMPS_PIECES) {
      expect(libelleChampBilan(champ)).not.toBe(champ);
    }
  });
});

describe("la scission de « Revenus & Charges »", () => {
  it("nomme les deux étiquettes, Revenus avant Charges juste après le patrimoine", async () => {
    const { sidebarSections } = await import("@/pages/FicheClient");
    const menu = sidebarSections.filter((s) => s.group === "Bilan patrimonial").map((s) => s.label);
    expect(menu).toContain("Revenus");
    expect(menu).not.toContain("Revenus & Charges");
    const patrimoine = menu.filter((l) => l.startsWith("Patrimoine")).length;
    expect(menu.indexOf("Revenus")).toBe(menu.indexOf("Patrimoine personnel") + patrimoine);
    // Fiscalité avant Charges.
    expect(menu.indexOf("Fiscalité")).toBe(menu.indexOf("Revenus") + 1);
    expect(menu.indexOf("Charges")).toBe(menu.indexOf("Fiscalité") + 1);
    // 30 s et non 10 : l'import à froid de FicheClient.tsx
    // prend ~7 s seul, et dépassait 10 s sous la suite complète.
  }, 30_000);
});
