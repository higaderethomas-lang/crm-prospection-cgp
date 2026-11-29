/**
 * Les VOLETS du portail client : coordonnées et pièces.
 *
 * Le portail a le format des fiches clients, des onglets à gauche, et un lien
 * envoyé pour récolter des pièces ou remplir un questionnaire ouvre directement
 * le bon onglet. Servi d'un bloc, le portail ferait lire à un client venu pour un
 * questionnaire une page qui parle d'abord de pièces.
 *
 * VOCABULAIRE FERMÉ, exactement comme le `?retour=` des fiches (`chemins.ts`)
 * et pour la même raison : la clé vient d'une URL, donc de l'extérieur. Une
 * clé inconnue ne sélectionne rien, elle retombe sur le volet par défaut -
 * jamais sur ce que l'URL demande.
 */

export const VOLETS_DEPOT = {
  coordonnees: "Coordonnées",
  pieces: "Pièces et dossiers",
} as const;

export type VoletDepot = keyof typeof VOLETS_DEPOT;

/** Le volet ouvert quand le lien n'en désigne aucun.
 *
 *  Les pièces : c'est ce pour quoi le portail a été construit, et ce que dit son
 *  premier écrit au client. Un lien sans intention ouvre donc le geste le plus
 *  fréquent, pas le premier onglet de la liste. */
export const VOLET_PAR_DEFAUT: VoletDepot = "pieces";

function estUnVolet(valeur: string | null): valeur is VoletDepot {
  return valeur !== null && valeur in VOLETS_DEPOT;
}

/** Le volet demandé par une URL de portail, ou le défaut.
 *
 *  Prend la chaîne de recherche entière (`location.search`) et non une clé
 *  déjà extraite : c'est ce qui garantit qu'aucun appelant ne lit le
 *  paramètre à sa façon. */
export function voletDepuisUrl(recherche: string): VoletDepot {
  const cle = new URLSearchParams(recherche).get("volet");
  return estUnVolet(cle) ? cle : VOLET_PAR_DEFAUT;
}

/** L'URL du portail POINTÉE sur un volet.
 *
 *  Seul endroit du front qui compose ce paramètre. Le back a le sien
 *  (`lien_depot.url_publique`), pour les mails qu'il écrit lui-même : deux
 *  composeurs, un seul vocabulaire, tenu par l'API.
 *
 *  Le volet par défaut ne s'écrit PAS dans l'URL : un lien de pièces reste
 *  celui qu'on envoyait hier, et les liens déjà partis continuent d'ouvrir
 *  la même chose. */
export function lienPortail(url: string, volet: VoletDepot): string {
  if (volet === VOLET_PAR_DEFAUT) return url;
  const separateur = url.includes("?") ? "&" : "?";
  return `${url}${separateur}volet=${volet}`;
}
