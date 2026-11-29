/**
 * La forme d'une adresse e-mail et d'un numéro de téléphone SAISIS, côté
 * écran.
 *
 * Le serveur reste la source de vérité et refuse en 422 : ces deux fonctions
 * ne servent qu'à dire le refus SOUS LE CHAMP, avant l'envoi. Elles recopient
 * ses règles mot pour mot, sans en ajouter :
 * - e-mail : `backend/app/schemas/adresses_mail.py` (`MOTIF_EMAIL`) ;
 * - téléphone : chiffres et séparateurs usuels, 9 à 15 chiffres (le même
 *   contrôle que la signature et la fiche cabinet).
 *
 * Le vide passe toujours : un champ facultatif laissé blanc n'est pas faux.
 */

const MOTIF_EMAIL = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[A-Za-z]{2,}$/;
const MOTIF_TELEPHONE = /^\+?[\d\s.\-()]+$/;

/** Le message à écrire sous le champ, ou null si la saisie convient. */
export function refusEmail(valeur: string): string | null {
  const rogne = valeur.trim();
  if (!rogne || MOTIF_EMAIL.test(rogne)) return null;
  return "Adresse e-mail invalide (exemple : nom@domaine.fr).";
}

/** Une adresse web de signature : vide, ou http(s) (`schemas/reglages.py`,
 *  `_url_verifiee`). Sans elle, le site web serait le
 *  seul champ de la signature à ne se refuser qu'au retour du serveur. */
export function refusAdresseHttp(valeur: string): string | null {
  const rogne = valeur.trim();
  if (!rogne || /^https?:\/\//i.test(rogne)) return null;
  return "L'adresse doit commencer par http:// ou https://.";
}

export function refusTelephone(valeur: string): string | null {
  const rogne = valeur.trim();
  if (!rogne) return null;
  const chiffres = [...rogne].filter((c) => /\d/.test(c)).length;
  if (MOTIF_TELEPHONE.test(rogne) && chiffres >= 9 && chiffres <= 15) return null;
  return "Numéro invalide (exemple : 06 12 34 56 78).";
}
