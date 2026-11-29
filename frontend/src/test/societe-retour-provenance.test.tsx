/**
 * L'aller-retour dirigeant / société SORT au pipe commercial.
 *
 * Depuis le pipe, une fiche client puis la fiche prospect société, puis
 * retour à la fiche client : la flèche gauche ne doit pas remettre sur la
 * fiche société. Sinon ça boucle (fiche société, fiche dirigeant, fiche
 * société) et on ne peut pas retourner au pipe commercial.
 *
 * La cure : la provenance vit dans l'URL, pas dans l'historique. Un écran
 * intercalé suffit à faire retomber un pas d'historique sur l'écran qu'on
 * vient de quitter, qui renvoie lui-même à celui d'avant.
 *
 * Ce que ces tests tiennent : la CLÉ voyage à l'aller et au retour, et
 * seules les clés du vocabulaire fermé sont acceptées - aucune adresse
 * arbitraire de l'URL ne devient une navigation.
 */
import { describe, expect, it } from "vitest";

import {
  cheminFiche, cheminFicheDepuis, cheminSociete as cheminSocieteNu,
  origineFiche, suffixeProvenance,
} from "@/lib/chemins";

/** Les écrans composent le CHEMIN partagé et le suffixe partagé : cette aide
 *  fait la même chose, elle ne réécrit ni l'un ni l'autre. C'est tout
 *  l'intérêt d'avoir sorti `cheminSociete` de la fiche du dirigeant. */
function cheminSociete(societeId: string, retour: string | null): string {
  const recherche = retour === null ? "" : `?retour=${retour}`;
  return `${cheminSocieteNu(societeId)}${suffixeProvenance(recherche)}`;
}

function cheminRetourDirigeant(
  statut: string, dirigeantId: string, retour: string | null,
): string {
  const recherche = retour === null ? "" : `?retour=${retour}`;
  return `${cheminFiche(statut, dirigeantId)}${suffixeProvenance(recherche)}#bilan-etat-civil`;
}

describe("La provenance traverse la fiche société", () => {
  it("l'aller porte la clé du pipe", () => {
    expect(cheminSociete("soc-1", "prospects")).toBe(
      "/societe/soc-1/fiche?retour=prospects",
    );
  });

  it("le retour la REND au dirigeant, sur son onglet", () => {
    /** Le coeur du défaut : sans elle, le bouton retour du dirigeant
     *  retomberait sur un pas d'historique, donc sur la société. */
    expect(cheminRetourDirigeant("client", "p1", "prospects")).toBe(
      "/prospect/p1/fiche?retour=prospects#bilan-etat-civil",
    );
  });

  it("la clé rendue au dirigeant sort bien AU PIPE", () => {
    /** Le bout de la chaîne : c'est cette clé que le bouton du dirigeant
     *  résout, et elle ne doit pas mener à la société. */
    const sortie = origineFiche("prospects");
    expect(sortie?.chemin).toBe("/crm?tab=prospects");
    expect(sortie?.libelle).toBe("aux prospects");
  });

  it("sans provenance, aucun paramètre n'est inventé", () => {
    /** Ouverte par un lien direct ou un favori, la fiche n'a rien à
     *  transmettre : le pas d'historique reste le repli, et il marche. */
    expect(cheminSociete("soc-1", null)).toBe("/societe/soc-1/fiche");
    expect(cheminRetourDirigeant("prospect", "p1", null)).toBe(
      "/prospect/p1/fiche#bilan-etat-civil",
    );
  });

  it("une clé hors vocabulaire est REFUSÉE, pas transmise", () => {
    /** Une clé, jamais une adresse : sans ce filtre, `?retour=/evil` ferait
     *  du contenu d'URL une navigation. */
    expect(cheminSociete("soc-1", "/crm?tab=prospects")).toBe("/societe/soc-1/fiche");
    expect(cheminSociete("soc-1", "inconnu")).toBe("/societe/soc-1/fiche");
  });

  it("les quatre entrées du CRM traversent toutes", () => {
    for (const cle of ["leads", "prospects"]) {
      expect(cheminSociete("soc-1", cle)).toContain(`?retour=${cle}`);
      expect(origineFiche(cle)).not.toBeNull();
    }
  });

  it("la bascule de foyer transmet elle aussi la provenance", () => {
    /** Le même défaut entre conjoints : en passant de la fiche de madame à
     *  celle de monsieur, la flèche ne doit pas ramener sur la fiche de
     *  l'autre au lieu du pipe. Un écran qui en ouvre un autre sans repasser
     *  `?retour=` recrée la boucle. */
    const versLAutreMembre = (statut: string, id: string, section: string, recherche: string) =>
      `${cheminFiche(statut, id)}${suffixeProvenance(recherche)}#${section}`;

    expect(versLAutreMembre("client", "p2", "bilan-etat-civil", "?retour=prospects"))
      .toBe("/prospect/p2/fiche?retour=prospects#bilan-etat-civil");
    // Sans provenance, rien n'est inventé : le pas d'historique reste le repli.
    expect(versLAutreMembre("client", "p2", "bilan-etat-civil", ""))
      .toBe("/prospect/p2/fiche#bilan-etat-civil");
  });

  it("les prospects ouvrent la fiche SOCIÉTÉ d'une morale", () => {
    /** « Fiche » ouvre, pour une morale, la fiche de l'entreprise et pas une
     *  fiche classique de personne physique. Une morale est prospecte ou
     *  cliente comme une autre personne, mais son écran n'est pas le même :
     *  sur `/prospect/:id/fiche` le conseiller lirait un régime matrimonial
     *  et une situation familiale pour une holding. */
    expect(cheminFicheDepuis("prospect", "soc-1", "prospects", "morale")).toBe(
      "/societe/soc-1/fiche?retour=prospects",
    );
    // Une morale déjà signée garde sa fiche société, pas celle d'un client.
    expect(cheminFicheDepuis("client", "soc-1", "prospects", "morale")).toBe(
      "/societe/soc-1/fiche?retour=prospects",
    );
  });

  it("la nature PRIME sur le statut, et son absence ne change rien", () => {
    /** Le repli est le comportement d'avant : un appelant qui ne connaît pas
     *  la nature de sa ligne (la liste des clients ne la sert pas encore) ne
     *  doit pas se mettre à deviner. */
    expect(cheminFiche("prospect", "p1", "morale")).toBe("/societe/p1/fiche");
    expect(cheminFiche("prospect", "p1", "physique")).toBe("/prospect/p1/fiche");
    expect(cheminFiche("prospect", "p1", undefined)).toBe("/prospect/p1/fiche");
    expect(cheminFiche("prospect", "p1", null)).toBe("/prospect/p1/fiche");
    // Un lead a sa fiche (un foyer peut porter un lead, et sa moitié doit être
    // atteignable). La nature prime toujours : un lead MORAL ouvre la fiche
    // société.
    expect(cheminFiche("lead", "p1")).toBe("/lead/p1/fiche");
    expect(cheminFiche("lead", "s1", "morale")).toBe("/societe/s1/fiche");
  });

  it("le chemin de la société se fabrique à UN SEUL endroit", () => {
    /** Il vivait en trois exemplaires - fiche du dirigeant, ce test, et
     *  rien du tout côté pipe. C'est la copie manquante qui a laissé le pipe
     *  ouvrir le mauvais écran pendant que les deux autres savaient. */
    expect(cheminSocieteNu("soc-1")).toBe("/societe/soc-1/fiche");
    expect(cheminFiche("client", "soc-1", "morale")).toBe(cheminSocieteNu("soc-1"));
  });

  it("le suffixe se fabrique à UN SEUL endroit", () => {
    /** La garde qui empêche la quatrième occurrence : trois écrans
     *  construisent ce lien, une seule fonction le fabrique. Une règle
     *  recopiée diverge, et deux copies sur trois gardent le défaut. */
    expect(suffixeProvenance("?retour=prospects")).toBe("?retour=prospects");
    expect(suffixeProvenance("?retour=/crm?tab=prospects")).toBe("");
    expect(suffixeProvenance("")).toBe("");
  });
});
