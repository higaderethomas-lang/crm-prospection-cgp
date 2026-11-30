/**
 * Ce que l'avis d'imposition propose se lit en grisé DANS le champ concerné
 * (revenus par déclarant, impôt, IFI, TMI, revenu imposable, nombre de
 * parts), pas dans le bandeau « D'après les pièces déposées ». Le CGP
 * s'appuie sur le grisé pour saisir lui-même ; une valeur déjà saisie n'est
 * jamais modifiée par un document ajouté ensuite.
 *
 * raccourci: déductions, réductions et crédits d'impôt : l'avis ne porte
 * qu'un total des réductions et crédits, la fiche les saisit ligne à ligne
 * par dispositif. Pas de grisé tant que la lecture ne les détaille pas.
 *
 * Le revenu fiscal de référence n'a pas de champ à l'écran (« Revenus du
 * foyer » est la somme des revenus saisis ; un RFR, déjà net des
 * abattements, n'y a pas sa place) : celui de l'avis reste au bandeau des
 * pièces, d'où il s'accepte.
 */
export const CHAMPS_LUS_EN_GRISE: ReadonlySet<string> = new Set([
  "impotRevenu",
  "ifiMontant",
  "tmi",
  "revenuImposable",
  "nbPartsSaisi",
  "personne1.revenuAnnuel",
  "personne2.revenuAnnuel",
]);
