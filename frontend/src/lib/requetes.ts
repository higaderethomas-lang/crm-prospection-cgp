/**
 * Réglages du client de requêtes partagé (`App.tsx`).
 *
 * UN 404 NE SE RETENTE PAS. Le défaut de
 * TanStack Query retente trois fois toute erreur, avec un délai croissant :
 * une fiche hors périmètre ou inconnue restait sept secondes sur
 * « Chargement de la fiche... » avant « Personne introuvable. », pour douze
 * requêtes refusées. Une ressource absente (404) ou refusée (403) ne change
 * pas d'avis au deuxième essai ; une panne (500, réseau coupé) peut, et
 * garde les trois essais du défaut.
 *
 * UN 429 NE SE RETENTE PAS NON PLUS : `trop_de_requetes` dit que le débit de la minute est
 * atteint ; trois nouveaux essais dans la même minute l'entretiennent au
 * lieu de le laisser retomber.
 *
 * UN 422 NE SE RETENTE PAS : le même corps est refusé à chaque essai. Un
 * écran de calcul gardait sinon sept secondes l'ancien résultat sous une saisie nouvelle
 * avant d'afficher le refus.
 */
import type { QueryClientConfig } from "@tanstack/react-query";

import { ApiError } from "@/lib/api-core";

const ESSAIS_MAX = 3;
const STATUTS_DEFINITIFS = new Set([403, 404, 422, 429]);

function retenterRequete(echecs: number, erreur: unknown): boolean {
  if (erreur instanceof ApiError && STATUTS_DEFINITIFS.has(erreur.status)) return false;
  return echecs < ESSAIS_MAX;
}

export function optionsClientRequetes(): QueryClientConfig {
  return { defaultOptions: { queries: { retry: retenterRequete } } };
}
