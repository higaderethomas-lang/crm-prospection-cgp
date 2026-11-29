/**
 * Les phrases des doublons de personnes. Partagées par l'aperçu de
 * l'import et les modales d'ajout : la même fiche se décrit de la même
 * façon partout.
 */
import type { CorrespondanceDoublon, CritereDoublon } from "./api-types";
import { nomComplet } from "./noms";

const LIBELLE_CRITERE: Record<CritereDoublon, string> = {
  email: "même email",
  telephone: "même téléphone",
  nom: "mêmes nom et prénom",
};

export function phraseCriteres(criteres: CritereDoublon[]): string {
  return criteres.map((c) => LIBELLE_CRITERE[c]).join(", ");
}

/** « lead de Claire MOREL (même email, même téléphone) ». */
function phraseFiche(c: CorrespondanceDoublon): string {
  const qui = `${c.statut}${c.archive ? " archivé" : ""}`;
  const de = c.conseiller_nom ? ` de ${c.conseiller_nom}` : " sans conseiller";
  return `${qui}${de} (${phraseCriteres(c.criteres)})`;
}

/** « Daniel LEMAIRE, lead de Claire MOREL (même email) ». */
export function phraseCorrespondance(c: CorrespondanceDoublon): string {
  return `${nomComplet(c.prenom, c.nom)}, ${phraseFiche(c)}`;
}

/** Accord du nom compté : « 1 contact », « 3 contacts ». */
export function compte(n: number, singulier: string, pluriel = `${singulier}s`): string {
  return `${n} ${n > 1 ? pluriel : singulier}`;
}
