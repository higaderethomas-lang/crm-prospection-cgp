/**
 * « + Ajouter un détenteur » d'un bien immobilier : au premier clic, le
 * détenteur déjà choisi en étiquette devient la première ligne de la liste, à
 * 100 % (un « Commun » à deux : une ligne par personne, 50 % chacune), et la
 * ligne ajoutée vient dessous. Sinon la liste s'ouvrirait sur une ligne vide,
 * étiquettes encore allumées au-dessus, et l'alerte « Les parts font 0 % »
 * avant toute saisie.
 *
 * Rien ne change pour le calcul : une liste qui nomme une ou deux personnes du
 * foyer se relit en attribution (`detenteurDeLaListe` de la fiche), une ligne
 * vide, d'enfant ou de société laisse l'attribution telle quelle
 * (`partsDuBien`, `repartition_des_detenteurs`).
 */
import type { DetenteurBien } from "@/lib/bilan-patrimoine";
import { estAttributionEnfant } from "@/lib/detenteur";

/** Un enfant proposé dans le menu d'une ligne sans identifiant encore : la
 *  fiche lui en donne un au choix (`choisirEnfant`), comme l'étiquette. */
export const REF_ENFANT_SANS_ID = "enfant-rang:";

export function detenteursDepuisLEtiquette({ cible, personnes, libelleEnfant }: {
  /** L'attribution retenue, résolue (`personne1`, `personne:<uuid>`, `Commun`, `enfant:<id>`), ou `null`. */
  cible: string | null;
  /** Les personnes du foyer (hors « Commun »), dans l'ordre de l'écran. */
  personnes: readonly { cle: string; libelle: string }[];
  /** Le prénom d'un enfant, par sa clé. */
  libelleEnfant: (cle: string) => string;
}): DetenteurBien[] {
  if (cible === null) return [];
  if (estAttributionEnfant(cible)) return [{ ref: cible, nom: libelleEnfant(cible), part: "100" }];
  if (cible === "Commun") {
    return personnes.length === 2 ? personnes.map((p) => ({ ref: p.cle, nom: p.libelle, part: "50" })) : [];
  }
  const personne = personnes.find((p) => p.cle === cible);
  return personne ? [{ ref: personne.cle, nom: personne.libelle, part: "100" }] : [];
}

/** Les lignes qui disent quelque chose : la ligne que « Ajouter un détenteur »
 *  vient de poser, encore vide (ni détenteur, ni nom, ni part), ne compte nulle
 *  part : détenteur retenu, répartition du résumé, patrimoine par détenteur
 *  (`partsDuBien`), loyers par personne. Jumelle de `_ligne_remplie`
 *  (`bilan_revenus.repartition_des_detenteurs`) : une ligne vide lue de trois
 *  façons ferait diverger l'écran et l'imprimé. */
export function lignesRemplies<D extends { ref?: string; nom?: string; part?: string }>(detenteurs: readonly D[]): D[] {
  return detenteurs.filter((d) => (d.ref ?? "") !== "" || (d.nom ?? "").trim() !== "" || (d.part ?? "").trim() !== "");
}

/** Une liste qui ne dit rien de plus que l'étiquette d'où elle est partie
 *  (« Ajouter un détenteur » puis la ligne ajoutée retirée) : elle s'efface,
 *  l'étiquette revient. Sans cela, un « Commun » cliqué puis retiré restait
 *  Joris 50 % · Mireille 50 % et sortait du « Commun » des barres. */
export function memeQueLeDepart(detenteurs: readonly DetenteurBien[], depart: readonly DetenteurBien[]): boolean {
  const remplies = lignesRemplies(detenteurs);
  return depart.length > 0 && remplies.length === depart.length
    && remplies.every((d, rang) => d.ref === depart[rang].ref && (d.part ?? "").trim() === depart[rang].part && !d.droit);
}
