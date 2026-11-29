import { File as NodeFile } from "node:buffer";
import { describe, expect, it } from "vitest";
import * as XLSX from "xlsx";
import {
  analyserMatrice, analyserTexte, dateNaissanceIso, lireFichierLeads,
  matriceDepuisTexte, versCsvNormalise,
} from "@/lib/import-leads";

/* En-têtes réels d'un export d'enrichissement (extrait : les colonnes utiles et
   leurs voisines piégeuses, dans l'ordre du fichier). */
const ENTETES_FULLENRICH = [
  "profileUrl", "fullName", "firstName", "lastName", "companyName", "title",
  "profileImageUrl",
  "First Name (Linkedin)", "Last Name (Linkedin)", "Full Name (Linkedin)",
  "Job Title (Linkedin)", "First Name", "Last Name", "Linkedin Url",
  "Company Name (Linkedin)", "Company LinkedIn Url",
  "Phone number (FullEnrich)", "Phone Status (FullEnrich)",
  "All Mobile Phone Numbers (FullEnrich)", "Row Status (FullEnrich)",
  "Linkedin Url(FullEnrich)",
];

function ligneFullEnrich(valeurs: Partial<Record<string, string>>): string[] {
  return ENTETES_FULLENRICH.map(e => valeurs[e] ?? "");
}

describe("analyserMatrice : export FullEnrich", () => {
  const matrice = [
    ENTETES_FULLENRICH,
    ligneFullEnrich({
      "First Name": "Gisèle", "Last Name": "Weber",
      title: "Senior Executive", companyName: "Horizon AM",
      profileUrl: "https://www.linkedin.com/sales/lead/ACwAABD6,NAME_SEARCH,kVVJ",
      "Linkedin Url": "https://www.linkedin.com/in/geraldineweiss",
      "Company LinkedIn Url": "https://www.linkedin.com/company/horizon-am",
      profileImageUrl: "https://media.licdn.com/dms/image/v2/photo-gisele.jpg",
      "Phone number (FullEnrich)": "+33 6 39 98 42 90",
      "All Mobile Phone Numbers (FullEnrich)": "+33 6 39 98 42 90",
      "Row Status (FullEnrich)": "Success",
    }),
    ligneFullEnrich({
      "First Name": "Jacky", "Last Name": "Boucher",
      "Phone number (FullEnrich)": "+33 6 39 98 51 63",
      "All Mobile Phone Numbers (FullEnrich)": "+33 6 39 98 51 63 | +212 6 00 00 17 38",
      "Row Status (FullEnrich)": "Success",
    }),
    ligneFullEnrich({
      "First Name": "Raoul", "Last Name": "Dumont",
      "Row Status (FullEnrich)": "Not found",
    }),
  ];

  it("retient les colonnes nues plutôt que les variantes suffixées", () => {
    const analyse = analyserMatrice(matrice);
    expect(analyse.colonnes).toEqual({
      nom: "Last Name", prenom: "First Name",
      telephone: "Phone number (FullEnrich)", email: null,
      titre_poste: "title", entreprise: "companyName", linkedin_url: "Linkedin Url",
      photo_url: "profileImageUrl", date_naissance: null, civilite: null,
    });
  });

  it("garde les lignes complètes et écarte celles sans téléphone", () => {
    const analyse = analyserMatrice(matrice);
    expect(analyse.lignes).toEqual([
      {
        nom: "Weber", prenom: "Gisèle", telephone: "+33 6 39 98 42 90", email: undefined,
        titre_poste: "Senior Executive", entreprise: "Horizon AM",
        linkedin_url: "https://www.linkedin.com/in/geraldineweiss",
        photo_url: "https://media.licdn.com/dms/image/v2/photo-gisele.jpg",
        // Les colonnes sans champ partent en commentaire de la fiche :
        // rien du fichier ne se perd.
        informations_supplementaires: [
          "profileUrl : https://www.linkedin.com/sales/lead/ACwAABD6,NAME_SEARCH,kVVJ",
          "Company LinkedIn Url : https://www.linkedin.com/company/horizon-am",
          "All Mobile Phone Numbers (FullEnrich) : +33 6 39 98 42 90",
          "Row Status (FullEnrich) : Success",
        ].join("\n"),
      },
      {
        nom: "Boucher", prenom: "Jacky", telephone: "+33 6 39 98 51 63", email: undefined,
        informations_supplementaires: [
          "All Mobile Phone Numbers (FullEnrich) : +33 6 39 98 51 63 | +212 6 00 00 17 38",
          "Row Status (FullEnrich) : Success",
        ].join("\n"),
      },
    ]);
    expect(analyse.nbIgnorees).toBe(1);
  });

  it("ne prend ni profileUrl (URL Sales Navigator) ni l'URL de l'entreprise", () => {
    const analyse = analyserMatrice([
      ["profileUrl", "Last Name", "Company LinkedIn Url", "Linkedin Url", "Phone number (FullEnrich)"],
      ["https://www.linkedin.com/sales/lead/ACwAA,NAME_SEARCH,x", "Weber",
        "https://www.linkedin.com/company/horizon-am",
        "https://www.linkedin.com/in/geraldineweiss", "+33 6 39 98 42 90"],
    ]);
    expect(analyse.colonnes?.linkedin_url).toBe("Linkedin Url");
    expect(analyse.lignes[0].linkedin_url).toBe("https://www.linkedin.com/in/geraldineweiss");
    expect(analyse.colonnes?.entreprise).toBeNull();
    expect(analyse.lignes[0].entreprise).toBeUndefined();
  });
});

describe("analyserMatrice : autres formes d'en-têtes", () => {
  it("reconnaît les en-têtes français canoniques", () => {
    const analyse = analyserMatrice([
      ["Nom", "Prénom", "Téléphone", "Email"],
      ["Martin", "Luc", "06 10 20 30 40", "l.martin@exemple.fr"],
    ]);
    expect(analyse.lignes).toEqual([
      { nom: "Martin", prenom: "Luc", telephone: "06 10 20 30 40", email: "l.martin@exemple.fr" },
    ]);
  });

  it("reconnaît les colonnes françaises du profil professionnel", () => {
    const analyse = analyserMatrice([
      ["Nom", "Téléphone", "Poste", "Entreprise", "LinkedIn", "Photo"],
      ["Martin", "06 10 20 30 40", "Directeur", "Acme", "https://www.linkedin.com/in/martin",
        "https://exemple.com/martin.jpg"],
    ]);
    expect(analyse.lignes).toEqual([
      {
        nom: "Martin", prenom: undefined, telephone: "06 10 20 30 40", email: undefined,
        titre_poste: "Directeur", entreprise: "Acme",
        linkedin_url: "https://www.linkedin.com/in/martin",
        photo_url: "https://exemple.com/martin.jpg",
      },
    ]);
  });

  it("scinde un nom complet quand il n'y a pas de colonnes nom/prénom", () => {
    const analyse = analyserMatrice([
      ["Full Name", "Mobile"],
      ["Paul Lefort", "+971 50 000 7159"],
    ]);
    expect(analyse.lignes).toEqual([
      { nom: "Lefort", prenom: "Paul", telephone: "+971 50 000 7159", email: undefined },
    ]);
  });

  it("trouve téléphone et email au contenu quand l'en-tête est muet", () => {
    const analyse = analyserMatrice([
      ["Nom", "Prénom", "Contact 1", "Contact 2"],
      ["Klein", "Serge", "+971 56 000 2716", "s.klein@exemple.fr"],
      ["Masson", "Hector", "+971 53 000 4082", ""],
    ]);
    expect(analyse.lignes[0]).toEqual({
      nom: "Klein", prenom: "Serge", telephone: "+971 56 000 2716", email: "s.klein@exemple.fr",
    });
  });

  it("écarte un email invalide sans écarter la ligne", () => {
    const analyse = analyserMatrice([
      ["Nom", "Téléphone", "Email"],
      ["Texier", "+213 550 00 17 63", "pas-un-email"],
    ]);
    expect(analyse.lignes).toEqual([
      { nom: "Texier", prenom: undefined, telephone: "+213 550 00 17 63", email: undefined },
    ]);
  });
});

describe("analyserMatrice : replis", () => {
  it("sans en-tête reconnu : positionnel livré (Nom;Prénom;Téléphone;Email)", () => {
    const analyse = analyserTexte("X;Y;Z;W\nFournier;Pascal;+971 56 000 5039;");
    expect(analyse.colonnes).toBeNull();
    expect(analyse.lignes).toEqual([
      { nom: "Fournier", prenom: "Pascal", telephone: "+971 56 000 5039", email: undefined },
    ]);
  });

  /* Une ligne collée SANS en-tête était lue
     comme en-tête, et l'aperçu annonçait « 0 contact à importer » sans rien
     écarter ni rien dire. Une première ligne qui porte un email ou un numéro
     est une donnée, pas un intitulé. */
  it("une première ligne qui porte un email ou un numéro est une donnée", () => {
    const analyse = analyserTexte("Lemaire;Daniel;06 77 77 77 71;daniel.lemaire.qa@exemple.fr");
    expect(analyse.lignes).toEqual([
      { nom: "Lemaire", prenom: "Daniel", telephone: "06 77 77 77 71", email: "daniel.lemaire.qa@exemple.fr" },
    ]);
  });

  it("un vrai en-tête qui porte une date reste un en-tête", () => {
    const analyse = analyserMatrice([
      ["Nom", "Prénom", "Téléphone", "2026-10-19"],
      ["Lemaire", "Daniel", "06 77 77 77 71", ""],
    ]);
    expect(analyse.colonnes?.nom).toBe("Nom");
    expect(analyse.lignes.map((l) => l.nom)).toEqual(["Lemaire"]);
  });

  it("plusieurs lignes sans en-tête : aucune n'est perdue", () => {
    const analyse = analyserTexte(
      "Lemaire;Daniel;06 77 77 77 71;\nFournier;Pascal;;pascal.fournier.qa@exemple.fr",
    );
    expect(analyse.lignes.map((l) => l.nom)).toEqual(["Lemaire", "Fournier"]);
  });

  /* Un titre en A1 au-dessus des en-têtes
     donnait « 0 contact à importer » et accusait 41 lignes « sans téléphone
     ni email valide », en-têtes compris. */
  /* Civilité et profession se perdaient
     sans un mot, et trois formats de numéro se côtoyaient dans la liste. */
  it("la civilité et la profession se lisent, le numéro se range par paires", () => {
    const analyse = analyserMatrice([
      ["Civilité", "NOM", "Prénom", "Téléphone", "Email", "Profession"],
      ["M.", "BOUCHER", "Jacky", "0611223302", "", "Gérant de fonds"],
      ["Madame", "COLLINS", "Katherine", "06.11.22.33.04", "", ""],
      ["Mr", "SCHMITT", "Jacques", "+33 6 11 22 33 03", "", ""],
      ["", "MASSON", "Hector", "+971 56 000 5039", "", ""],
    ]);
    expect(analyse.lignes.map((l) => [l.civilite, l.telephone, l.titre_poste])).toEqual([
      ["M.", "06 11 22 33 02", "Gérant de fonds"],
      ["Mme", "06 11 22 33 04", undefined],
      ["M.", "+33 6 11 22 33 03", undefined],
      [undefined, "+971 56 000 5039", undefined],
    ]);
    // Et la civilité fait le tour par la zone de saisie.
    expect(analyserTexte(versCsvNormalise(analyse.lignes)).lignes[1].civilite).toBe("Mme");
  });

  it("une ligne de titre au-dessus des en-têtes ne fait perdre aucun contact", () => {
    const analyse = analyserMatrice([
      ["Contacts salon Patrimonia - Lyon - octobre 2026", "", "", "", ""],
      ["", "", "", "", ""],
      ["Civilité", "NOM", "Prénom", "Téléphone", "Email"],
      ["M.", "BOUCHER", "Jacky", "06 11 22 33 01", "jacky.boucher.qa@exemple.fr"],
      ["Mme", "COLLINS", "Katherine", "06.11.22.33.04", ""],
    ]);
    expect(analyse.colonnes?.nom).toBe("NOM");
    expect(analyse.lignes.map((l) => l.nom)).toEqual(["BOUCHER", "COLLINS"]);
    expect(analyse.ecartees).toEqual([]);
  });

  it("du binaire xlsx lu comme texte ne produit aucun contact fantôme", () => {
    const garbage = 'PK xl/_rels/workbook.xml.rels<?xml version="1.0"?>\n' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n' +
      '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>';
    expect(analyserTexte(garbage).lignes).toEqual([]);
  });
});

describe("matriceDepuisTexte", () => {
  it("choisit le séparateur majoritaire de la première ligne", () => {
    expect(matriceDepuisTexte("a,b,c\n1,2,3")).toEqual([["a", "b", "c"], ["1", "2", "3"]]);
    expect(matriceDepuisTexte("a;b\n1;2")).toEqual([["a", "b"], ["1", "2"]]);
    expect(matriceDepuisTexte("a\tb\n1\t2")).toEqual([["a", "b"], ["1", "2"]]);
  });
});

describe("bout en bout xlsx", () => {
  it("un fichier .xlsx réel traverse lireFichierLeads puis l'analyse", async () => {
    const feuilleVide = XLSX.utils.aoa_to_sheet([[""]]);
    const feuille = XLSX.utils.aoa_to_sheet([
      ["First Name", "Last Name", "Phone number (FullEnrich)"],
      ["Bastien", " Garnier ", "+33 6 39 98 74 28"],
    ]);
    const classeur = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(classeur, feuilleVide, "Vide");
    XLSX.utils.book_append_sheet(classeur, feuille, "Feuil1");
    const tampon = XLSX.write(classeur, { type: "array", bookType: "xlsx" });
    // `File` de `node:buffer`, importé explicitement. Le motif d'origine (celui
    // de jsdom n'implémente pas `arrayBuffer()`) est caduc : ce
    // fichier tourne en `environment: "node"`, où le `File`
    // global convient. L'import explicite est gardé parce qu'il ne dépend
    // d'aucun environnement, donc le test reste juste des deux côtés.
    const fichier = new NodeFile([tampon], "export.xlsx") as unknown as File;
    const matrice = await lireFichierLeads(fichier);
    expect(analyserMatrice(matrice).lignes).toEqual([
      { nom: "Garnier", prenom: "Bastien", telephone: "+33 6 39 98 74 28", email: undefined },
    ]);
  });
});

describe("versCsvNormalise", () => {
  it("réécrit au format canonique à 9 colonnes (date de naissance en 9e)", () => {
    expect(versCsvNormalise([{ nom: "Weber", prenom: "Gisèle", telephone: "+33 6 39 98 42 90" }]))
      .toBe("Nom;Prénom;Téléphone;Email;Poste;Entreprise;LinkedIn;Photo;Date de naissance;Civilité\nWeber;Gisèle;+33 6 39 98 42 90;;;;;;;");
  });

  it("fait le tour complet sans perdre le profil professionnel", () => {
    const lignes = [{
      nom: "Weber", prenom: "Gisèle", telephone: "+33 6 39 98 42 90", email: undefined,
      titre_poste: "Senior Executive", entreprise: "Horizon AM",
      linkedin_url: "https://www.linkedin.com/in/geraldineweiss",
      photo_url: "https://media.licdn.com/dms/image/v2/photo-gisele.jpg",
    }];
    expect(analyserTexte(versCsvNormalise(lignes)).lignes).toEqual(lignes);
  });
});

describe("date de naissance", () => {
  it("détecte la colonne optionnelle et normalise en ISO", () => {
    const analyse = analyserMatrice([
      ["Nom", "Téléphone", "Date de naissance"],
      ["Martin", "06 10 20 30 40", "12/05/1986"],
      ["Durand", "06 11 22 33 44", ""],
    ]);
    expect(analyse.colonnes?.date_naissance).toBe("Date de naissance");
    expect(analyse.lignes[0].date_naissance).toBe("1986-05-12");
    expect(analyse.lignes[1].date_naissance).toBeUndefined();
  });

  it("accepte l'ISO, refuse le texte libre et les dates impossibles", () => {
    expect(dateNaissanceIso("1986-05-12")).toBe("1986-05-12");
    expect(dateNaissanceIso("12/05/1986")).toBe("1986-05-12");
    expect(dateNaissanceIso("31/02/1986")).toBeUndefined();
    expect(dateNaissanceIso("vers 1986")).toBeUndefined();
    expect(dateNaissanceIso("")).toBeUndefined();
  });

  it("ne confond pas « Nom de naissance » avec la date de naissance", () => {
    const analyse = analyserMatrice([
      ["Nom", "Nom de naissance", "Téléphone"],
      ["Martin", "Petit", "06 10 20 30 40"],
    ]);
    expect(analyse.colonnes?.date_naissance).toBeNull();
    expect(analyse.lignes[0].date_naissance).toBeUndefined();
  });

  it("le format canonique porte la date en 9e colonne et se re-parse tel quel", () => {
    const csv = versCsvNormalise([
      { nom: "Martin", telephone: "06 10 20 30 40", date_naissance: "1986-05-12" },
    ]);
    expect(csv.split("\n")[0].endsWith(";Date de naissance;Civilité")).toBe(true);
    const reAnalyse = analyserTexte(csv);
    expect(reAnalyse.lignes[0].date_naissance).toBe("1986-05-12");
  });
});

/* ------------------------------------------------------------------ */
/* Guillemets et sauts de ligne (défaut vécu)                          */
/* ------------------------------------------------------------------ */

describe("Lecture d'un CSV réel : les guillemets font frontière", () => {
  it("un champ cité qui contient le séparateur reste UNE cellule", () => {
    /** Le défaut d'origine, dans sa forme la plus courte : sans cette
     *  règle, « Lille, Nord, France » se cassait en trois et décalait
     *  toute la fin de la ligne. La société atterrissait sous Téléphone. */
    const matrice = matriceDepuisTexte(
      'lastName,location,phone\nDupin,"Lille, Nord, France",06 11 22 33 44',
    );
    expect(matrice[1]).toEqual(["Dupin", "Lille, Nord, France", "06 11 22 33 44"]);
  });

  it("un champ cité qui contient un saut de ligne ne coupe pas l'enregistrement", () => {
    /** Les descriptions d'entreprise en contiennent : le fichier d'origine
     *  comptait 1823 lignes pour 200 contacts. */
    const matrice = matriceDepuisTexte(
      'lastName,summary\nDupin,"Conseiller.\nDeux lignes."\nWeber,Gérante',
    );
    expect(matrice).toHaveLength(3);
    expect(matrice[1]).toEqual(["Dupin", "Conseiller.\nDeux lignes."]);
    expect(matrice[2]).toEqual(["Weber", "Gérante"]);
  });

  it("deux guillemets dans un champ cité valent un guillemet", () => {
    const matrice = matriceDepuisTexte('nom,note\nDupin,"dit ""le sage"""');
    expect(matrice[1][1]).toBe('dit "le sage"');
  });

  it("le séparateur se mesure hors citation, sur le premier enregistrement", () => {
    /** Compter sur tout le texte ferait gagner la virgule dès qu'une
     *  description en contient plus que l'en-tête n'a de points-virgules. */
    const matrice = matriceDepuisTexte(
      'nom;note\nDupin;"a, b, c, d, e, f"\nWeber;"g, h, i, j, k, l"',
    );
    expect(matrice[1]).toEqual(["Dupin", "a, b, c, d, e, f"]);
  });

  it("un fichier Windows ne laisse pas de retour chariot dans les cellules", () => {
    const matrice = matriceDepuisTexte("nom;phone\r\nDupin;06 11 22 33 44\r\n");
    expect(matrice[0]).toEqual(["nom", "phone"]);
    expect(matrice[1]).toEqual(["Dupin", "06 11 22 33 44"]);
  });
});
