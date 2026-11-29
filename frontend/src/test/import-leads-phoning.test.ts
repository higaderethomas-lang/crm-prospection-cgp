/**
 * Le fichier de phoning : l'import lit ses
 * en-têtes (`dirigeant_nom`, `raison_sociale`, `ca`, `resultat_net`,
 * `operationnelle_*`, `commentaire`...) et remplit toute la fiche, y compris
 * après l'aller-retour par la zone de saisie.
 */
import { describe, expect, it } from "vitest";

import {
  analyserMatrice, analyserTexte, effectifImport, montantImport, versCsvNormalise,
} from "@/lib/import-leads";

const ENTETES = [
  "dirigeant_nom", "dirigeant_prenom", "qualite", "annee_naissance", "telephone",
  "email", "linkedin_url", "siren", "raison_sociale", "forme_juridique", "ca",
  "resultat_net", "exercice_finances", "code_naf", "adresse", "code_postal",
  "commune", "departement_libelle", "region", "operationnelle_nom",
  "operationnelle_siren", "operationnelle_ca", "operationnelle_effectif",
  "operationnelle_activite", "operationnelles_autres", "commentaire",
  "source_donnees", "base_legale", "date_collecte", "date_purge_prevue",
];
const LIGNE = [
  "TEXIER", "Jacky", "Président", "1962", "06 12 34 56 78",
  "jacky@texier.test", "", "123456789", "Texier Holding", "SAS", "2 500 000 €",
  "310000", "2024", "6420Z", "1 rue de la Paix", "69001",
  "Lyon", "Rhône", "Auvergne-Rhône-Alpes", "Texier Industrie",
  "987654321", "8000000", "6 sept.",
  "Mécanique", "Texier Immo", "Rappeler après 18 h; pas le lundi",
  "Pappers", "Intérêt légitime", "01/10/2026", "2029-10-01",
];

describe("import du fichier fichier de phoning", () => {
  it("lit l'identité et toute la fiche", () => {
    const { lignes } = analyserMatrice([ENTETES, LIGNE]);
    expect(lignes).toHaveLength(1);
    expect(lignes[0]).toMatchObject({
      nom: "TEXIER", prenom: "Jacky", titre_poste: "Président", annee_naissance: 1962,
      email: "jacky@texier.test", entreprise: "Texier Holding",
      entreprise_siren: "123456789", entreprise_forme: "SAS",
      entreprise_ca: 2_500_000, entreprise_resultat: 310_000,
      entreprise_exercice: "2024", entreprise_naf: "6420Z",
      entreprise_ville: "Lyon", entreprise_region: "Auvergne-Rhône-Alpes",
      societe_op_nom: "Texier Industrie", societe_op_siren: "987654321",
      societe_op_ca: 8_000_000, entreprise_effectif: "6-9",
      entreprise_activite: "Mécanique", entreprise_autres: "Texier Immo",
      commentaire_import: "Rappeler après 18 h; pas le lundi",
      source_donnees: "Pappers", base_legale: "Intérêt légitime",
      date_collecte: "2026-10-01", date_purge: "2029-10-01",
    });
  });

  it("garde tout après l'aller-retour par la zone de saisie", () => {
    const { lignes } = analyserMatrice([ENTETES, LIGNE]);
    const relu = analyserTexte(versCsvNormalise(lignes)).lignes;
    expect(relu).toEqual(lignes);
  });

  it("un fichier sans ces colonnes ne change pas de forme", () => {
    const { lignes } = analyserMatrice([["Nom", "Prénom", "Téléphone"], ["GARNIER", "Bastien", "0611223344"]]);
    expect(Object.keys(lignes[0]).filter((k) => lignes[0][k as keyof typeof lignes[0]] !== undefined))
      .toEqual(["nom", "prenom", "telephone"]);
    expect(versCsvNormalise(lignes).split("\n")[0]).toBe(
      "Nom;Prénom;Téléphone;Email;Poste;Entreprise;LinkedIn;Photo;Date de naissance;Civilité",
    );
  });

  it("une colonne « Canal » n'est pas lue comme le CA", () => {
    const { lignes } = analyserMatrice([["Nom", "Téléphone", "Canal"], ["DODD", "0611223344", "12"]]);
    expect(lignes[0].entreprise_ca).toBeUndefined();
  });

  it("un classeur rend ses cellules formatées : milliers et dates Excel", () => {
    expect(montantImport("1,250,000")).toBe(1_250_000);
    expect(montantImport("1.250.000")).toBe(1_250_000);
    expect(montantImport("1.250.000,40")).toBe(1_250_000);
    expect(montantImport("1,250,000.40")).toBe(1_250_000);
    expect(montantImport("-310,000")).toBe(-310_000);
    expect(montantImport("1250000,6")).toBe(1_250_001);
    expect(effectifImport("9/6/25")).toBe("6-9");
    const { lignes } = analyserMatrice([
      ["dirigeant_nom", "telephone", "ca", "date_collecte", "date_purge_prevue"],
      ["DODD", "0611223344", "2,500,000", "10/1/26", "15/01/2029"],
    ]);
    expect(lignes[0]).toMatchObject({ entreprise_ca: 2_500_000, date_collecte: "2026-10-01", date_purge: "2029-01-15" });
  });

  it("un retour chariot seul dans une cellule ne coupe pas la ligne relue", () => {
    const lignes = [{ nom: "DODD", telephone: "0611223344", commentaire_import: "ligne 1\rligne 2" }];
    expect(analyserTexte(versCsvNormalise(lignes)).lignes).toHaveLength(1);
  });

  it("montants et effectifs se nettoient comme dans fichier de phoning", () => {
    expect(montantImport("1 250 000,4 €")).toBe(1_250_000);
    expect(montantImport("")).toBeUndefined();
    expect(effectifImport("06/09/2025")).toBe("6-9");
    expect(effectifImport("2025-09-06")).toBe("6-9");
    expect(effectifImport("10-19")).toBe("10-19");
  });
});

describe("colonnes sans champ : commentaire de la fiche", () => {
  it("adresse, code postal, département du fichier fichier de phoning partent en « Colonne : valeur »", () => {
    const { lignes } = analyserMatrice([ENTETES, LIGNE]);
    expect(lignes[0].informations_supplementaires).toBe(
      "adresse : 1 rue de la Paix\ncode_postal : 69001\ndepartement_libelle : Rhône",
    );
  });

  it("une cellule vide ne s'écrit pas, une ligne sans rien n'a pas d'informations", () => {
    const { lignes } = analyserMatrice([
      ["Nom", "Téléphone", "Statut CRM", "Notes"],
      ["DODD", "0611223344", "", "Ami de Serge"],
      ["GARNIER", "0622334455", "", ""],
    ]);
    expect(lignes[0].informations_supplementaires).toBe("Notes : Ami de Serge");
    expect(lignes[1].informations_supplementaires).toBeUndefined();
  });

  it("survit à l'aller-retour par la zone de saisie", () => {
    const { lignes } = analyserMatrice([ENTETES, LIGNE]);
    expect(analyserTexte(versCsvNormalise(lignes)).lignes).toEqual(lignes);
  });
});

describe("les dates ambiguës du fichier", () => {
  it("une date impossible dans l'ordre attendu se lit dans l'autre, ou pas du tout", () => {
    const lire = (v: string) => analyserMatrice([
      ["dirigeant_nom", "telephone", "date_collecte"], ["DODD", "0611223344", v],
    ]).lignes[0];
    expect(lire("19/10/26").date_collecte).toBe("2026-10-19");
    expect(lire("10/19/2026").date_collecte).toBe("2026-10-19");
    expect(lire("31/02/2026").date_collecte).toBeUndefined();
    expect(lire("31/02/2026").informations_supplementaires).toBe("date_collecte : 31/02/2026");
  });

  it("sans colonne téléphone nommée, un SIREN ou une date n'est jamais pris pour le numéro", () => {
    const { lignes } = analyserMatrice([
      ["Dirigeant Nom", "SIREN", "Date purge prévue", "Email"],
      ["DODD", "123456789", "31/12/2029", "d@dodd.test"],
    ]);
    expect(lignes[0].telephone).toBeUndefined();
    expect(lignes[0].entreprise_siren).toBe("123456789");
  });

  it("un montant illisible part en commentaire, et les formes comptables se lisent", () => {
    expect(montantImport("(1,250,000)")).toBe(-1_250_000);
    expect(montantImport("−5000")).toBe(-5000);
    expect(montantImport("310.000")).toBe(310_000);
    expect(montantImport("12,5")).toBe(13);
    expect(montantImport("0,250")).toBe(0);
    const { lignes } = analyserMatrice([["dirigeant_nom", "telephone", "ca"], ["DODD", "0611223344", "1 250 k€"]]);
    expect(lignes[0].entreprise_ca).toBeUndefined();
    expect(lignes[0].informations_supplementaires).toBe("ca : 1 250 k€");
  });
});
