/**
 * Le groupe de sociétés : détention, ordre de synthèse, profondeur.
 *
 * Rattacher les sociétés entre elles, en
 * déduire deux tableaux et un schéma. Les trois lisent la même chaîne de
 * détention ; ces tests tiennent cette chaîne, pas les pixels des trois
 * surfaces qui la dessinent.
 */
import { describe, expect, it } from "vitest";

import {
  DETENTION_DIRECTE, detenteursDe, detentionsDe, detientEnAmont,
  detenteursPossibles, estHolding,
  ordreSyntheseRangs, partsTotales, profondeurDe,
} from "@/lib/groupe-societes";
import { societeVierge } from "@/pages/FicheClient";

function societe(surcharge: Record<string, unknown> = {}) {
  return { ...societeVierge(), ...surcharge };
}

describe("Qui détient qui", () => {
  it("une société sans détenteur est détenue en direct", () => {
    /** Le stockage garde la chaîne VIDE pour « en direct » : c'est l'absence
     *  de détenteur, pas un détenteur qui s'appellerait `direct`. Le jeton du
     *  menu est une affaire d'écran (Radix refuse `value=""`). */
    const seule = societe({ nom: "Lefort Participations" });
    expect(detenteursDe([seule], seule)).toEqual([]);
    expect(DETENTION_DIRECTE).toBe("direct");
  });

  it("une société détenue par une autre la retrouve par son identifiant", () => {
    /** Un identifiant, jamais un nom : l'entête de la société est justement
     *  le champ qu'on renomme le plus, et un lien par nom se casserait à la
     *  première correction. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const fille = societe({ nom: "Garnier Industrie", detenuPar: holding.id });
    expect(detenteursDe([holding, fille], fille).map((s) => s.nom))
      .toEqual(["Lefort Participations"]);
  });

  it("un détenteur supprimé de la liste rend la détention directe", () => {
    /** Rien ne casse : le lien pointe dans le vide, la personne physique est
     *  le repli exact. */
    const orpheline = societe({ nom: "Garnier Industrie", detenuPar: "disparue" });
    expect(detenteursDe([orpheline], orpheline)).toEqual([]);
  });
});

describe("Les cycles sont refusés à la saisie", () => {
  it("une société ne se propose pas elle-même comme détentrice", () => {
    const une = societe({ nom: "Lefort Participations" });
    const deux = societe({ nom: "Garnier Industrie" });
    expect(detenteursPossibles([une, deux], 0).map((s) => s.nom))
      .toEqual(["Garnier Industrie"]);
  });

  it("une descendante ne se propose pas comme détentrice de son aïeule", () => {
    /** Sans ce filtre, deux clics suffisent à écrire A détenue par B détenue
     *  par A : ni le tableau ni le schéma ne savent la dessiner, et le
     *  conseiller ne peut plus la défaire depuis l'écran. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const fille = societe({ nom: "Garnier Industrie", detenuPar: holding.id });
    const groupe = [holding, fille];
    expect(detientEnAmont(groupe, fille, holding)).toBe(true);
    expect(detenteursPossibles(groupe, 0)).toEqual([]);
  });

  it("un cycle DÉJÀ écrit ne fait pas boucler la lecture", () => {
    /** Une fiche corrompue ne doit pas figer l'écran : la borne rend la
     *  main plutôt que de tourner. */
    const une = societe({ nom: "Lefort Participations" });
    const deux = societe({ nom: "Garnier Industrie" });
    const boucle = [{ ...une, detenuPar: deux.id }, { ...deux, detenuPar: une.id }];
    expect(profondeurDe(boucle, boucle[0])).toBeLessThanOrEqual(boucle.length + 1);
  });
});

describe("L'ordre et la profondeur de la synthèse", () => {
  it("la holding passe en première ligne", () => {
    /** Le PDF le demande ainsi, et c'est la lecture du groupe : on lit la
     *  tête avant les filles. */
    const exploitation = societe({ nom: "Garnier Industrie" });
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const liste = [exploitation, holding];
    expect(ordreSyntheseRangs(liste).map((r) => liste[r].nom))
      .toEqual(["Lefort Participations", "Garnier Industrie"]);
  });

  it("« est-ce une holding » se lit à UN SEUL endroit", () => {
    /** Le volet holding du formulaire, l'ordre des tableaux et le schéma la
     *  posent tous : deux champs (une nature ET une case à cocher) auraient
     *  permis d'être une exploitation et une holding à la fois, et les trois
     *  surfaces auraient fini par ne plus dire la même chose. */
    expect(estHolding(societe({ nature: "holding" }))).toBe(true);
    expect(estHolding(societe({ nature: "exploitation" }))).toBe(false);
    expect(estHolding(societe())).toBe(false);
  });

  it("à statut égal, l'ordre de saisie est conservé", () => {
    /** Tri stable : le tableau doit se lire dans l'ordre du formulaire juste
     *  au-dessus de lui. Deux ordres pour la même liste se lisent comme deux
     *  listes. */
    const une = societe({ nom: "Boucher Immobilier" });
    const deux = societe({ nom: "Garnier Industrie" });
    const trois = societe({ nom: "Dumont Conseil" });
    const liste = [une, deux, trois];
    expect(ordreSyntheseRangs(liste).map((r) => liste[r].nom))
      .toEqual(["Boucher Immobilier", "Garnier Industrie", "Dumont Conseil"]);
  });

  it("la profondeur compte les étages de détention", () => {
    /** C'est la RANGÉE du schéma : 0 sous la personne physique, 1 sous une
     *  holding, 2 sous la fille d'une holding. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const fille = societe({ nom: "Garnier Industrie", detenuPar: holding.id });
    const petiteFille = societe({ nom: "Boucher Immobilier", detenuPar: fille.id });
    const groupe = [holding, fille, petiteFille];
    expect(profondeurDe(groupe, holding)).toBe(0);
    expect(profondeurDe(groupe, fille)).toBe(1);
    expect(profondeurDe(groupe, petiteFille)).toBe(2);
  });

  it("l'ordre en RANGS désigne la même société que l'ordre en lignes", () => {
    /** C'est par le rang que le tableau éditable écrit : « la première
     *  ligne » doit être la holding, en seconde position de saisie. */
    const exploitation = societe({ nom: "Garnier Industrie" });
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    expect(ordreSyntheseRangs([exploitation, holding])).toEqual([1, 0]);
  });
});

describe("Plusieurs détenteurs en parallèle", () => {
  /** Le cas cité mot pour mot : « une SCI a besoin de deux associés, la
   *  holding en détient 95 % et la personne physique 5 % en direct ». */
  const holding = societe({ nom: "Lefort Participations", nature: "holding", parts: "100" });
  const sci = societe({
    nom: "Boucher Immobilier", detenuPar: holding.id, parts: "95",
    autresDetenteurs: [{ detenuPar: "", parts: "5" }],
  });
  const groupe = [holding, sci];

  it("les liens se lisent dans l'ordre, le principal en tête", () => {
    expect(detentionsDe(sci)).toEqual([
      { detenuPar: holding.id, parts: "95" },
      { detenuPar: "", parts: "5" },
    ]);
    // Une fiche d'avant, sans la clé, n'a qu'un lien.
    expect(detentionsDe(holding)).toEqual([{ detenuPar: "", parts: "100" }]);
  });

  it("le total détenu additionne les liens : 95 + 5 = 100", () => {
    expect(partsTotales(sci)).toBe(100);
    expect(partsTotales(holding)).toBe(100);
    // « 33,5 % » se lit en nombre ; rien de saisi reste « pas dit ».
    expect(partsTotales(societe({ parts: "33,5 %" }))).toBe(33.5);
    expect(partsTotales(societe({ parts: "" }))).toBeNull();
  });

  it("la SCI se dessine SOUS la holding, même détenue en direct par ailleurs", () => {
    /** Les deux flèches descendent vers elle : de la holding et de la
     *  personne physique. La rangée est celle du détenteur le plus profond. */
    expect(profondeurDe(groupe, sci)).toBe(1);
    expect(detenteursDe(groupe, sci).map((s) => s.nom)).toEqual(["Lefort Participations"]);
  });

  it("un cycle par un lien complémentaire est refusé comme les autres", () => {
    /** La holding ne peut pas se proposer comme détenue par la SCI, qui
     *  descend d'elle par un lien complémentaire. */
    const exploitation = societe({ nom: "Garnier Industrie" });
    const tenueParUnAutreLien = societe({
      nom: "Boucher Immobilier", detenuPar: "", parts: "5",
      autresDetenteurs: [{ detenuPar: exploitation.id, parts: "95" }],
    });
    const deux = [exploitation, tenueParUnAutreLien];
    expect(detientEnAmont(deux, tenueParUnAutreLien, exploitation)).toBe(true);
    expect(detenteursPossibles(deux, 0)).toEqual([]);
  });
});
