/**
 * Le jeton de session dans le `localStorage` (clé `crm.jeton`), et sa lecture.
 * Module sans dépendance, séparé de `lib/auth` : `api-core` y oublie le jeton
 * sur un 401 sans charger le reste de l'authentification.
 */
export const CLE_JETON = "crm.jeton";
/** L'adresse de la dernière connexion : sert à rouvrir une session neuve après
 *  un changement de mot de passe (le jeton courant porte encore l'ancien
 *  drapeau `doit_changer_mdp`). */
export const CLE_EMAIL = "crm.email";
/** Événement émis dans l'onglet courant à chaque changement du jeton. */
export const EVENEMENT_SESSION = "crm:session";

export interface Session {
  jeton: string;
  utilisateurId: string;
  expireLe: number | null;
  doitChangerMdp: boolean;
}

export function lireStockage(cle: string): string | null {
  try {
    return window.localStorage.getItem(cle);
  } catch {
    return null;
  }
}

export function ecrireStockage(cle: string, valeur: string | null): void {
  try {
    if (valeur === null) window.localStorage.removeItem(cle);
    else window.localStorage.setItem(cle, valeur);
  } catch {
    // Stockage refusé (navigation privée stricte) : la session ne survivra
    // pas au rechargement, rien de plus.
  }
}

function decoderBase64Url(segment: string): string {
  const base64 = segment.replace(/-/g, "+").replace(/_/g, "/");
  const complete = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
  const binaire = atob(complete);
  const octets = Uint8Array.from(binaire, (c) => c.charCodeAt(0));
  return new TextDecoder().decode(octets);
}

/** Lit les claims d'un JWT, sans en vérifier la signature (c'est le rôle du
 *  serveur). Rend `null` sur un jeton illisible. */
function lireClaims(jeton: string): Record<string, unknown> | null {
  const morceaux = jeton.split(".");
  if (morceaux.length !== 3) return null;
  try {
    const claims = JSON.parse(decoderBase64Url(morceaux[1]));
    return claims && typeof claims === "object" ? (claims as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** La session tirée d'un jeton, ou `null` s'il est illisible ou expiré. */
export function sessionDepuisJeton(jeton: string | null, maintenant = Date.now()): Session | null {
  if (!jeton) return null;
  const claims = lireClaims(jeton);
  if (!claims || typeof claims.sub !== "string") return null;
  const exp = typeof claims.exp === "number" ? claims.exp * 1000 : null;
  if (exp !== null && exp <= maintenant) return null;
  return {
    jeton,
    utilisateurId: claims.sub,
    expireLe: exp,
    doitChangerMdp: claims.doit_changer_mdp === true,
  };
}

function notifier(): void {
  window.dispatchEvent(new Event(EVENEMENT_SESSION));
}

export function lireSession(): Session | null {
  return sessionDepuisJeton(lireStockage(CLE_JETON));
}

export function poserJeton(jeton: string | null): void {
  ecrireStockage(CLE_JETON, jeton);
  notifier();
}

/** Oublie le jeton (déconnexion, ou 401 du serveur). */
export function oublierJeton(): void {
  poserJeton(null);
}

