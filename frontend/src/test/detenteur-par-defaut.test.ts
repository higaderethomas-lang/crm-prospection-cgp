/**
 * Le détenteur par défaut, logique et toujours modifiable. « Commun » n'est
 * plus pré-coché partout.
 */
import { describe, expect, it } from "vitest";
import {
  communPermis, detenteurApresChangement, detenteurParDefaut, detenteursAutorises,
  enCommunaute, personneDeLOnglet, supportIndividuel, type ContexteDetenteur,
} from "@/lib/detenteur";
import { TYPES_PAR_BLOC } from "@/lib/bilan-patrimoine";

type Cle = "romy" | "jean" | "Commun";
const VUE_DU_FOYER: ContexteDetenteur<Cle> = {
  personnes: ["romy", "jean"], commun: "Commun", personneOuverte: null, coupleEnCommunaute: false,
};
const FICHE_DE_JEAN: ContexteDetenteur<Cle> = { ...VUE_DU_FOYER, personneOuverte: "jean" };

/* Le commun
   n'est permis que sur le compte courant et « Autre » des disponibilités, et
   sur l'assurance-vie, le contrat de capitalisation et « Autre » (co-adhésion)
   des supports financiers. L'assurance-vie n'est plus seulement individuelle. */
describe("où « Commun » est permis, par type d'actif", () => {
  it.each([
    ["disponibilites", "Compte courant"], ["disponibilites", "Compte de dépôt / courant"], ["disponibilites", "Autre"],
    ["investie", "Assurance-vie"], ["investie", "Assurance vie"], ["investie", "Contrat de capitalisation"], ["investie", "Autre"],
  ] as const)("%s, %s : commun permis", (bloc, type) => {
    expect(supportIndividuel({ type, bloc })).toBe(false);
    expect(detenteursAutorises(VUE_DU_FOYER, { famille: "placement", type, bloc })).toEqual(["romy", "jean", "Commun"]);
  });
  it.each([
    ["disponibilites", "Livret A"], ["disponibilites", "LDDS"], ["disponibilites", "LEP"],
    ["disponibilites", "Compte sur livret"], ["disponibilites", "PEL"], ["disponibilites", "CEL"],
    ["disponibilites", "Livret jeune"], ["disponibilites", "CAT (compte à terme)"],
    ["investie", "Compte-titres ordinaire (CTO)"], ["investie", "PEA"], ["investie", "PEA-PME"],
    ["investie", "PEE (plan d'épargne entreprise)"], ["investie", "Actions"], ["investie", "Obligations"],
  ] as const)("%s, %s : individuel, Monsieur ou Madame seulement", (bloc, type) => {
    expect(supportIndividuel({ type, bloc })).toBe(true);
    expect(detenteursAutorises(VUE_DU_FOYER, { famille: "placement", type, bloc })).toEqual(["romy", "jean"]);
  });
  it("la table suit la liste de saisie : un type renommé dans `TYPES_PAR_BLOC` se verrait ici", () => {
    const communs = (bloc: "disponibilites" | "investie") =>
      TYPES_PAR_BLOC[bloc].filter((type) => !supportIndividuel({ type, bloc }));
    expect(communs("disponibilites")).toEqual(["Compte courant", "Autre"]);
    expect(communs("investie")).toEqual(["Assurance-vie", "Contrat de capitalisation", "Autre"]);
    expect(TYPES_PAR_BLOC.retraite.filter((type) => !supportIndividuel({ type, bloc: "retraite" }))).toEqual([]);
    expect(TYPES_PAR_BLOC.alternatifs.every((type) => !supportIndividuel({ type, bloc: "alternatifs" }))).toBe(true);
  });
  it("une ligne d'avant sans `bloc` se range par son type, puis suit la même règle", () => {
    expect(supportIndividuel({ type: "PEL" })).toBe(true);
    expect(supportIndividuel({ type: "Compte courant" })).toBe(false);
    expect(supportIndividuel({ type: "PEA" })).toBe(true);
    expect(supportIndividuel({ type: "Assurance-vie" })).toBe(false);
    // « Autre » sans bloc reste aux supports financiers : commun permis.
    expect(supportIndividuel({ type: "Autre" })).toBe(false);
  });
  it("un type hors liste (saisie d'avant) est individuel dans les disponibilités et les supports", () => {
    expect(supportIndividuel({ type: "Livret bleu", bloc: "disponibilites" })).toBe(true);
    expect(supportIndividuel({ type: "SCPI en direct", bloc: "investie" })).toBe(true);
  });
  it("les placements alternatifs restent libres (rien dit à l'appel)", () => {
    expect(supportIndividuel({ type: "Crypto-actifs", bloc: "alternatifs" })).toBe(false);
    expect(supportIndividuel({ type: "Objets d'art et de collection" })).toBe(false);
  });
  it("une ligne sans type n'est encore rien : le commun reste proposé jusqu'au choix du type", () => {
    expect(supportIndividuel({ type: "", bloc: "disponibilites" })).toBe(false);
    expect(supportIndividuel({ type: "", bloc: "investie" })).toBe(false);
    expect(supportIndividuel({ type: "" })).toBe(false);
  });
});

describe("les supports individuels par nature", () => {
  it.each(["Livret A", "LDDS", "LEP", "PEA", "PEA-PME"])(
    "%s est individuel", (type) => expect(supportIndividuel({ type })).toBe(true),
  );
  it("toute l'épargne retraite est individuelle, PER d'avant compris", () => {
    expect(supportIndividuel({ type: "PER individuel", bloc: "retraite" })).toBe(true);
    expect(supportIndividuel({ type: "", bloc: "retraite" })).toBe(true);
    expect(supportIndividuel({ type: "PER" })).toBe(true);
  });
  it.each(["Compte courant", "Contrat de capitalisation", "Assurance-vie", "Crypto-actifs", ""])(
    "%s peut être commun", (type) => expect(supportIndividuel({ type })).toBe(false),
  );
  it("« Commun » n'est pas proposé pour un PER : Monsieur ou Madame seulement", () => {
    expect(detenteursAutorises(VUE_DU_FOYER, { famille: "placement", type: "PER individuel", bloc: "retraite" }))
      .toEqual(["romy", "jean"]);
    expect(detenteursAutorises(VUE_DU_FOYER, { famille: "placement", type: "Contrat de capitalisation" }))
      .toEqual(["romy", "jean", "Commun"]);
  });
  it("un PER ajouté sur la vue du foyer va au référent, jamais au commun", () => {
    expect(detenteurParDefaut(VUE_DU_FOYER, { famille: "placement", type: "", bloc: "retraite" })).toBe("romy");
    expect(detenteurParDefaut(VUE_DU_FOYER, { famille: "placement", type: "Livret A" })).toBe("romy");
  });
});

describe("la fiche ouverte décide", () => {
  it("vue du foyer : « Commun »", () => {
    expect(detenteurParDefaut(VUE_DU_FOYER, { famille: "placement", type: "" })).toBe("Commun");
    expect(detenteurParDefaut(VUE_DU_FOYER, { famille: "bien", type: "" })).toBe("Commun");
  });
  it("fiche d'une personne : ce qui est ajouté lui appartient", () => {
    expect(detenteurParDefaut(FICHE_DE_JEAN, { famille: "placement", type: "" })).toBe("jean");
    expect(detenteurParDefaut(FICHE_DE_JEAN, { famille: "bien", type: "Résidence secondaire" })).toBe("jean");
    expect(detenteurParDefaut(FICHE_DE_JEAN, { famille: "placement", type: "PEA" })).toBe("jean");
  });
});

describe("sur l'écran du foyer : l'onglet de personne choisi est la fiche ouverte", () => {
  const ouvert = (onglet: Cle | null): ContexteDetenteur<Cle> => ({
    ...VUE_DU_FOYER, personneOuverte: personneDeLOnglet(VUE_DU_FOYER.personnes, onglet),
  });
  it("aucun onglet de personne choisi : vue du foyer, « Commun »", () => {
    expect(ouvert(null).personneOuverte).toBeNull();
    expect(detenteurParDefaut(ouvert(null), { famille: "placement", type: "" })).toBe("Commun");
  });
  it("onglet de Jean choisi (pas le référent) : ce qui est ajouté est à Jean, PER compris", () => {
    expect(detenteurParDefaut(ouvert("jean"), { famille: "placement", type: "" })).toBe("jean");
    expect(detenteurParDefaut(ouvert("jean"), { famille: "placement", type: "", bloc: "retraite" })).toBe("jean");
    expect(detenteurParDefaut(ouvert("jean"), { famille: "revenu", categorie: "fonciers" })).toBe("jean");
  });
  it("la résidence principale en communauté reste commune, onglet ouvert ou non", () => {
    const communaute = { ...ouvert("jean"), coupleEnCommunaute: true };
    expect(detenteurParDefaut(communaute, { famille: "bien", type: "Résidence principale" })).toBe("Commun");
  });
  it("un onglet qui ne désigne pas une personne de la liste (commun, membre parti) : vue du foyer", () => {
    expect(personneDeLOnglet(VUE_DU_FOYER.personnes, "Commun")).toBeNull();
    expect(personneDeLOnglet<Cle>(["romy"], "jean")).toBeNull();
  });
});

describe("la résidence principale d'un couple marié en communauté", () => {
  const COMMUNAUTE = { ...FICHE_DE_JEAN, coupleEnCommunaute: true };
  it("est commune par défaut, même depuis la fiche d'une personne", () => {
    expect(detenteurParDefaut(COMMUNAUTE, { famille: "bien", type: "Résidence principale" })).toBe("Commun");
    expect(detenteurParDefaut(COMMUNAUTE, { famille: "bien", type: "Résidence secondaire" })).toBe("jean");
  });
  it("hors communauté, la règle de la fiche ouverte s'applique", () => {
    expect(detenteurParDefaut(FICHE_DE_JEAN, { famille: "bien", type: "Résidence principale" })).toBe("jean");
  });
  it.each([
    ["Marié(e)", "Communauté réduite aux acquêts", true],
    ["Remarié(e)", "Communauté universelle", true],
    ["Marié(e)", "", true],
    ["Marié(e)", "Séparation de biens", false],
    ["Marié(e)", "Participation aux acquêts", false],
    ["Pacsé(e)", "PACS - indivision", false],
    ["Union libre", "", false],
    ["", "", false],
  ] as const)("%s, « %s » : communauté = %s", (situation, regime, attendu) => {
    expect(enCommunaute(situation, regime)).toBe(attendu);
  });
});

describe("les revenus", () => {
  type T = "personne1" | "personne2" | "foyer";
  const REVENUS: ContexteDetenteur<T> = {
    personnes: ["personne2", "personne1"], commun: "foyer", personneOuverte: null, coupleEnCommunaute: false,
  };
  it("salaires et pensions toujours individuels", () => {
    for (const categorie of ["traitements_salaires", "pensions_retraites", "bnc", "bic"]) {
      expect(communPermis({ famille: "revenu", categorie })).toBe(false);
      expect(detenteursAutorises(REVENUS, { famille: "revenu", categorie })).toEqual(["personne2", "personne1"]);
    }
  });
  it("« Foyer » seulement pour les revenus fonciers et de capitaux", () => {
    expect(detenteursAutorises(REVENUS, { famille: "revenu", categorie: "fonciers" }))
      .toEqual(["personne2", "personne1", "foyer"]);
    expect(communPermis({ famille: "revenu", categorie: "rcm_dividendes" })).toBe(true);
    expect(communPermis({ famille: "revenu", categorie: "rcm_interets" })).toBe(true);
  });
  it("un salaire ajouté sur la vue du foyer va au référent", () => {
    expect(detenteurParDefaut(REVENUS, { famille: "revenu", categorie: "traitements_salaires" })).toBe("personne2");
    expect(detenteurParDefaut(REVENUS, { famille: "revenu", categorie: "fonciers" })).toBe("foyer");
  });
});

describe("Toujours modifiable : ce qui change quand la nature change", () => {
  it("le type choisi après l'ajout pose le vrai défaut, tant que le détenteur n'a pas été touché", () => {
    const vierge = { famille: "placement", type: "" } as const;
    const per = { famille: "placement", type: "PER individuel", bloc: "retraite" } as const;
    expect(detenteurApresChangement<Cle>("Commun", VUE_DU_FOYER, vierge, per)).toBe("romy");
    const COMMUNAUTE = { ...FICHE_DE_JEAN, coupleEnCommunaute: true };
    expect(detenteurApresChangement<Cle>(
      "jean", COMMUNAUTE, { famille: "bien", type: "" }, { famille: "bien", type: "Résidence principale" },
    )).toBe("Commun");
  });
  it("un choix du CGP est gardé, sauf « Commun » sur un support qui ne l'admet pas", () => {
    const av = { famille: "placement", type: "Assurance-vie", bloc: "investie" } as const;
    const pea = { famille: "placement", type: "PEA", bloc: "investie" } as const;
    expect(detenteurApresChangement<Cle>("jean", VUE_DU_FOYER, av, pea)).toBe("jean");
    expect(detenteurApresChangement<Cle>("Commun", VUE_DU_FOYER, av, pea)).toBe("romy");
    expect(detenteurApresChangement<Cle>("jean", VUE_DU_FOYER, { famille: "placement", type: "" }, av)).toBe("jean");
    // Bloc B : un compte courant commun passé en PEL quitte « Commun ».
    const courant = { famille: "placement", type: "Compte courant", bloc: "disponibilites" } as const;
    const pel = { famille: "placement", type: "PEL", bloc: "disponibilites" } as const;
    expect(detenteurApresChangement<Cle>("Commun", FICHE_DE_JEAN, courant, pel)).toBe("jean");
    expect(detenteurApresChangement<Cle>("Commun", VUE_DU_FOYER, pel, courant)).toBe("Commun");
  });
  it("un revenu passé en salaire quitte « Foyer » ; une personne choisie reste", () => {
    type T = "personne1" | "personne2" | "foyer";
    const ctx: ContexteDetenteur<T> = {
      personnes: ["personne1", "personne2"], commun: "foyer", personneOuverte: null, coupleEnCommunaute: false,
    };
    const fonciers = { famille: "revenu", categorie: "fonciers" } as const;
    const salaire = { famille: "revenu", categorie: "traitements_salaires" } as const;
    expect(detenteurApresChangement<T>("foyer", ctx, fonciers, salaire)).toBe("personne1");
    expect(detenteurApresChangement<T>("personne2", ctx, salaire, fonciers)).toBe("personne2");
  });
});

/* Un titre de société (AGA, BSPCE) suit
   la règle commune ; attribué nommément, il n'est jamais commun. */
describe("le détenteur proposé d'un titre de société", () => {
  it("la personne de l'onglet affiché, la référente sinon, jamais « Commun »", () => {
    expect(detenteurParDefaut(FICHE_DE_JEAN, { famille: "titre" })).toBe("jean");
    expect(detenteurParDefaut(VUE_DU_FOYER, { famille: "titre" })).toBe("romy");
    expect(communPermis({ famille: "titre" })).toBe(false);
  });
});
