/**
 * Heuristique du badge « N pièces reçues » du bloc Lien de dépôt.
 *
 * Règle : le badge s'allume quand une pièce est arrivée
 * APRÈS la dernière consultation de la fiche, jamais par un drapeau « lu »
 * (le badge revient de lui-même au dépôt suivant).
 *
 * Aucune trace de consultation n'existe côté serveur : l'heuristique la
 * plus sobre est un horodatage local par personne (localStorage du poste).
 * Assumé et documenté : le badge est propre au navigateur du CGP (un autre
 * poste a sa propre mémoire de visite), ce qui colle à l'usage (chaque CGP
 * consulte ses fiches depuis son poste). La fiche lit la visite PRÉCÉDENTE
 * au montage puis consigne la nouvelle : le badge reste allumé pendant la
 * visite en cours et s'éteint à la suivante, sauf nouveau dépôt entre-temps.
 */

const cleVisite = (personneId: string) => `crm.fiche-visite.${personneId}`;

/** Horodatage ISO de la visite précédente de la fiche, nul si première
 *  visite (ou stockage indisponible : le badge s'allume alors dès qu'une
 *  pièce existe, le repli est du côté du signal). */
export function lireVisiteFiche(personneId: string): string | null {
  try {
    return window.localStorage.getItem(cleVisite(personneId));
  } catch {
    return null;
  }
}

/** Consigne la visite courante. Tolérant au stockage indisponible
 *  (navigation privée Safari) : le badge restera allumé, jamais d'erreur. */
export function consignerVisiteFiche(personneId: string, quand = new Date().toISOString()): void {
  try {
    window.localStorage.setItem(cleVisite(personneId), quand);
  } catch {
    // Stockage indisponible : tant pis pour l'extinction du badge.
  }
}

/** Vrai quand une pièce est arrivée après la visite précédente. Comparés
 *  en Date, jamais en chaînes : le serveur a pu servir
 *  « +00:00 » quand la mémoire locale porte « Z », et la comparaison
 *  lexicographique de deux formats différents faussait le badge. Un
 *  horodatage illisible vaut faux : jamais un badge sur du bruit. */
export function nouvellesPiecesDepuis(
  dernierePieceLe: string | null | undefined,
  visitePrecedente: string | null,
): boolean {
  if (!dernierePieceLe) return false;
  if (visitePrecedente === null) return true;
  const piece = Date.parse(dernierePieceLe);
  const visite = Date.parse(visitePrecedente);
  if (Number.isNaN(piece) || Number.isNaN(visite)) return false;
  return piece > visite;
}

/** Le compte du badge, prêt à afficher : N quand des pièces sont arrivées
 *  après la visite précédente, 0 sinon. Helper UNIQUE du badge :
 *  FicheClient (compteur du menu) et LienDepotSection (badge
 *  du bloc) dupliquaient la même composition. */
export function nbPiecesNouvelles(
  etat:
    | { nb_pieces_recues: number; derniere_piece_le: string | null }
    | undefined,
  visitePrecedente: string | null,
): number {
  if (!etat || etat.nb_pieces_recues <= 0) return 0;
  return nouvellesPiecesDepuis(etat.derniere_piece_le, visitePrecedente)
    ? etat.nb_pieces_recues
    : 0;
}
