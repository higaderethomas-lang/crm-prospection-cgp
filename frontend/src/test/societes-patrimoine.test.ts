/**
 * Le patrimoine professionnel est une LISTE de sociétés.
 *
 * Chaque société se rattache à une personne : quand les deux membres du
 * foyer sont entrepreneurs, il faut des sociétés différentes et pouvoir
 * choisir lesquelles sont individuelles et lesquelles sont communes.
 *
 * Ce que ces tests tiennent, dans l'ordre du risque :
 * 1. **le total ne bouge pas** : ce qui était compté dans le patrimoine
 *    professionnel l'est toujours, au centime, quelle que soit la forme
 *    d'où la fiche vient ;
 * 2. **aucune société n'est inventée** : trois cases remplies ne font pas
 *    trois entreprises, c'est la même, mal modélisée ;
 * 3. **aucun montant ne part chez le mauvais conjoint** : ce qui est
 *    ambigu va au commun ;
 * 4. la conversion est une LECTURE, elle ne se rejoue jamais sur une fiche
 *    déjà convertie.
 */
import { describe, expect, it } from "vitest";

import {
  defaultFiche, defaultPersonne, ficheDepuisDonnees, fusionnerFiche,
  projeterSocietes, quotePartSociete,
} from "@/pages/FicheClient";
import { resumeBilanConserve } from "@/components/crm/BilanConserveCard";

/* Roster fictif fermé : Pierre et Gisèle Weber, Bastien Garnier. */
const pierre = { ...defaultPersonne, civilite: "M." as const, nom: "Weber", prenom: "Pierre" };
const gisele = { ...defaultPersonne, civilite: "Mme" as const, nom: "Weber", prenom: "Gisèle" };

const resumeVide = {
  telephone: null, email: null, ville: null, code_postal: null,
  profession: null, notes_objectifs: null, date_naissance: null,
  conseiller_id: null,
};

/** Le patrimoine professionnel tel que les totaux de la fiche le comptent :
 *  la somme des valorisations de la liste. */
const totalSocietes = (societes: { valorisation: string }[]) =>
  societes.reduce((total, s) => total + parseFloat(s.valorisation || "0"), 0);

describe("ce que devient une fiche existante", () => {
  it("UNE case de membre remplie : son attribution est connue, elle est gardée", () => {
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      detientSociete: true, nomSociete: "Bellerive Gestion", formeSociete: "SAS",
      partsSociete: "60",
      valorisationSocietePersonne2: "250000",
    });
    expect(fiche.societes).toEqual([
      { nom: "Bellerive Gestion", forme: "SAS", valorisation: "250000", parts: "60", attribution: "personne2" },
    ]);
  });

  it("la case COMMUNE seule : la pastille du bloc tranche", () => {
    /** La valorisation d'une fiche d'avant les trois cases vit dans la case
     *  commune, et c'est `societeAttribution` (la pastille du bloc entier)
     *  qui dit à qui elle est. */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      valorisationSociete: "250000", societeAttribution: "personne1",
    });
    expect(fiche.societes[0].attribution).toBe("personne1");
    expect(fiche.societes[0].valorisation).toBe("250000");
  });

  it("pastille héritée que la civilité tranche : le bon membre", () => {
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      valorisationSociete: "250000", societeAttribution: "Madame",
    });
    expect(fiche.societes[0].attribution).toBe("personne2");
  });

  it("pastille héritée AMBIGUË : le commun, jamais un conjoint au hasard", () => {
    /** Deux conjoints de même civilité : « Monsieur » ne désigne plus
     *  personne. Le commun n'affirme rien de faux. */
    const bastien = { ...defaultPersonne, civilite: "M." as const, nom: "Garnier", prenom: "Bastien" };
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: bastien,
      valorisationSociete: "250000", societeAttribution: "Monsieur",
    });
    expect(fiche.societes[0].attribution).toBe("Commun");
  });

  it("PLUSIEURS cases remplies : UNE société, la somme, en commun", () => {
    /** Trois cases remplies ne font pas trois entreprises : c'est la même,
     *  mal modélisée. Et plus rien ne dit à qui elle est : le commun est la
     *  seule réponse honnête, le conseiller corrige s'il sait. */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      nomSociete: "Bellerive Gestion",
      valorisationSociete: "50000",
      valorisationSocietePersonne1: "150000",
      valorisationSocietePersonne2: "100000",
      societeAttribution: "personne1",
    });
    expect(fiche.societes).toHaveLength(1);
    expect(fiche.societes[0].valorisation).toBe("300000");
    expect(fiche.societes[0].attribution).toBe("Commun");
  });

  it("AUCUNE case, mais une société décrite : la ligne est gardée, sans montant", () => {
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele,
      detientSociete: true, nomSociete: "Bellerive Gestion", formeSociete: "SAS",
    });
    expect(fiche.societes).toEqual([
      { nom: "Bellerive Gestion", forme: "SAS", valorisation: "", parts: "", attribution: "Commun" },
    ]);
  });

  it("rien de renseigné : aucune société inventée, et rien d'effacé", () => {
    /** `detientSociete` seul à vrai (case cochée, aucune donnée) ne décrit
     *  aucune entreprise. La clé reste telle quelle : elle témoigne encore
     *  d'un bilan rempli côté serveur (`bilan_commun_rempli`), la vider
     *  ferait perdre ce témoin sans rien gagner. */
    const fiche = ficheDepuisDonnees({
      personne1: pierre, personne2: gisele, detientSociete: true,
    });
    expect(fiche.societes).toEqual([]);
    expect(fiche.detientSociete).toBe(true);
  });

  it("les anciennes clés se vident : rien n'est compté deux fois", () => {
    const fiche = ficheDepuisDonnees({
      detientSociete: true, nomSociete: "Bellerive Gestion", formeSociete: "SAS",
      partsSociete: "60", valorisationSociete: "250000",
    });
    expect(fiche.nomSociete).toBe("");
    expect(fiche.formeSociete).toBe("");
    expect(fiche.partsSociete).toBe("");
    expect(fiche.valorisationSociete).toBe("");
    expect(fiche.valorisationSocietePersonne1).toBe("");
    expect(fiche.valorisationSocietePersonne2).toBe("");
    expect(fiche.detientSociete).toBe(false);
  });

  it("la civilité pré-remplie depuis le CRM tranche la pastille héritée", () => {
    /** L'ordre compte : la conversion se joue APRÈS le pré-remplissage. */
    const fiche = fusionnerFiche(
      { personne2: gisele, valorisationSociete: "250000", societeAttribution: "Monsieur" },
      { nom: "Weber", prenom: "Pierre", civilite: "M.", ...resumeVide },
    );
    expect(fiche.societes[0].attribution).toBe("personne1");
  });
});

describe("le total du patrimoine professionnel ne bouge pas", () => {
  it("une case, plusieurs cases : la somme est identique avant et après", () => {
    const cas: Record<string, string>[] = [
      { valorisationSociete: "250000" },
      { valorisationSocietePersonne1: "250000" },
      {
        valorisationSociete: "50000",
        valorisationSocietePersonne1: "150000",
        valorisationSocietePersonne2: "100000",
      },
    ];
    for (const donnees of cas) {
      const avant =
        parseFloat(donnees.valorisationSociete || "0") +
        parseFloat(donnees.valorisationSocietePersonne1 || "0") +
        parseFloat(donnees.valorisationSocietePersonne2 || "0");
      const fiche = ficheDepuisDonnees(donnees);
      expect(totalSocietes(fiche.societes)).toBe(avant);
    }
  });
});

describe("le patrimoine compte la QUOTE-PART, pas la société entière", () => {
  /** 33 % d'une société valorisée 2 M comptent 33 % x 2 M, pas 2 M.
   *  L'écran demande la valorisation ET le pourcentage, et un total qui n'en
   *  lirait qu'un montrerait à un dirigeant minoritaire un patrimoine qui
   *  n'est pas le sien. */
  it("33 % d'une société de 2 M valent 660 000 euros", () => {
    expect(quotePartSociete({ valorisation: "2000000", parts: "33" }))
      .toBe(660000);
  });

  it("95 % par la holding et 5 % en direct : seuls les 5 % directs pèsent", () => {
    /** Ça ne s'additionne pas : les 95 % détenus via la holding sont déjà
     *  dans la valorisation de la holding ; les compter encore additionnerait
     *  la holding et ses filiales. */
    expect(quotePartSociete({
      valorisation: "500000", parts: "95", detenuPar: "holding-1",
      autresDetenteurs: [{ detenuPar: "", parts: "5" }],
    })).toBe(25000);
    expect(quotePartSociete({
      valorisation: "500000", parts: "60", detenuPar: "holding-1",
      autresDetenteurs: [{ detenuPar: "", parts: "10" }],
    })).toBe(50000);
  });

  it("détenue seulement via la holding : rien de plus au foyer", () => {
    expect(quotePartSociete({ valorisation: "1900000", parts: "100", detenuPar: "holding-1" }))
      .toBe(0);
  });

  it("un pourcentage VIDE vaut 100 %", () => {
    /** Une société détenue seul : personne ne pense à écrire « 100 », et
     *  réduire faute de saisie ferait disparaître un patrimoine réel. */
    expect(quotePartSociete({ valorisation: "500000", parts: "" }))
      .toBe(500000);
    expect(quotePartSociete({ valorisation: "500000" })).toBe(500000);
  });

  it("un pourcentage ABERRANT vaut le montant entier", () => {
    /** Mieux vaut le montant entier qu'un multiple de lui : un « 150 »
     *  saisi par erreur ne doit pas gonfler le patrimoine de moitié. */
    for (const parts of ["0", "-10", "150"]) {
      expect(quotePartSociete({ valorisation: "500000", parts })).toBe(500000);
    }
  });

  it("100 % ne change rien", () => {
    expect(quotePartSociete({ valorisation: "250000", parts: "100" }))
      .toBe(250000);
  });
});

describe("la conversion ne se joue qu'une fois", () => {
  it("la présence de `societes` suffit, même vide", () => {
    /** Le front envoie la forme complète de `FicheData` : la clé est là dès
     *  le premier enregistrement. Sans ce test de PRÉSENCE, une liste vidée
     *  volontairement se repeuplerait des anciennes clés à chaque
     *  ouverture. */
    const fiche = ficheDepuisDonnees({
      societes: [], nomSociete: "Bellerive Gestion", valorisationSociete: "250000",
    });
    expect(fiche.societes).toEqual([]);
    expect(fiche.nomSociete).toBe("Bellerive Gestion");
  });

  it("rejouer la projection ne crée pas une seconde société", () => {
    const donnees = { nomSociete: "Bellerive Gestion", valorisationSociete: "250000" };
    const fiche = ficheDepuisDonnees(donnees);
    projeterSocietes(donnees, fiche);
    expect(fiche.societes).toHaveLength(1);
  });

  it("une fiche déjà en liste garde ses lignes telles quelles", () => {
    const societes = [
      { nom: "Bellerive Gestion", forme: "SAS", valorisation: "250000", parts: "100", attribution: "personne1" as const },
      { nom: "Manufacture Vercors", forme: "SARL", valorisation: "80000", parts: "50", attribution: "personne2" as const },
    ];
    const fiche = ficheDepuisDonnees({ societes });
    expect(fiche.societes).toEqual(societes);
    expect(totalSocietes(fiche.societes)).toBe(330000);
  });
});

describe("le bilan conservé lit les deux formes", () => {
  it("une liste de sociétés", () => {
    const lignes = resumeBilanConserve({
      societes: [{ valorisation: "250000" }, { valorisation: "80000" }],
    });
    expect(lignes.find((l) => l.libelle === "Société")?.montant).toBe(330000);
  });

  it("un bilan conservé d'avant la liste se lit à l'identique", () => {
    /** Un bilan conservé n'est plus jamais rouvert, donc jamais converti :
     *  il peut porter l'ancienne forme pour toujours. */
    const lignes = resumeBilanConserve({
      valorisationSociete: "50000", valorisationSocietePersonne2: "200000",
    });
    expect(lignes.find((l) => l.libelle === "Société")?.montant).toBe(250000);
  });
});

describe("le patrimoine net compte les sociétés de la liste", () => {
  it("une fiche par défaut n'en porte aucune", () => {
    expect(defaultFiche.societes).toEqual([]);
  });
});
