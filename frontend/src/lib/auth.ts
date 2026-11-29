/**
 * Module unique d'authentification.
 *
 * Contrat : `POST /auth/connexion` rend un JWT (`jeton`) que le front garde en
 * `localStorage` sous la clé `crm.jeton` et envoie en `Authorization: Bearer`.
 * Le jeton porte `sub`, `iat`, `exp` et `doit_changer_mdp`. La déconnexion
 * oublie le jeton, sans appel au serveur. Sur un 401, `api-core` vide le jeton
 * et renvoie au login.
 */
import { API_BASE_URL } from "@/lib/url-api";
import {
  CLE_EMAIL,
  CLE_JETON,
  EVENEMENT_SESSION,
  ecrireStockage,
  lireSession,
  lireStockage,
  oublierJeton,
  poserJeton,
  sessionDepuisJeton,
  type Session,
} from "@/lib/jeton";

export {
  CLE_JETON,  lireSession,   sessionDepuisJeton,
};
export type { Session };

/** Erreur d'authentification portant le code du serveur
 *  (`identifiants_invalides`, `erreur_http`...). */
class ErreurAuth extends Error {
  code: string;
  status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ErreurAuth";
    this.status = status;
    this.code = code;
  }
}

export function doitChangerMotDePasse(session: Session | null): boolean {
  return session?.doitChangerMdp === true;
}

async function lireErreur(reponse: Response): Promise<ErreurAuth> {
  let code = "erreur_http";
  let message = `Erreur ${reponse.status}`;
  try {
    const corps = await reponse.json();
    const erreur = corps?.erreur ?? corps?.detail;
    if (erreur && typeof erreur === "object") {
      if (typeof erreur.code === "string") code = erreur.code;
      if (typeof erreur.message === "string") message = erreur.message;
    }
  } catch {
    // Corps illisible : le statut suffit.
  }
  if (reponse.status === 401 && code === "erreur_http") code = "identifiants_invalides";
  return new ErreurAuth(reponse.status, code, message);
}

// Connexion par email + mot de passe. Lève une `ErreurAuth` en cas d'échec :
// à la charge de l'appelant de produire un message adapté.
export async function connexion(email: string, motDePasse: string): Promise<void> {
  const reponse = await fetch(`${API_BASE_URL}/auth/connexion`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, mot_de_passe: motDePasse }),
  });
  if (!reponse.ok) {
    throw await lireErreur(reponse);
  }
  const corps = (await reponse.json()) as { jeton?: string };
  if (!corps.jeton || !sessionDepuisJeton(corps.jeton)) {
    throw new ErreurAuth(reponse.status, "reponse_illisible", "Réponse de connexion illisible.");
  }
  ecrireStockage(CLE_EMAIL, email);
  poserJeton(corps.jeton);
}

// Connexion automatique (`CONNEXION_AUTOMATIQUE` côté serveur) : ouvre la
// session sans mot de passe sur un poste local. Rend `false`, sans lever,
// quand le serveur la refuse ou qu'il est injoignable : on repart du login.
export async function connexionAutomatique(): Promise<boolean> {
  try {
    const reponse = await fetch(`${API_BASE_URL}/auth/connexion-automatique`, {
      method: "POST",
    });
    if (!reponse.ok) return false;
    const corps = (await reponse.json()) as { jeton?: string };
    if (!corps.jeton || !sessionDepuisJeton(corps.jeton)) return false;
    poserJeton(corps.jeton);
    return true;
  } catch {
    return false;
  }
}

export async function deconnexion(): Promise<void> {
  ecrireStockage(CLE_EMAIL, null);
  oublierJeton();
}

// Reconnexion du compte courant avec `motDePasse` (après un changement : le
// jeton courant porte encore l'ancien drapeau).
async function reconnecterAvec(motDePasse: string): Promise<void> {
  const email = lireStockage(CLE_EMAIL);
  if (!email) {
    throw new ErreurAuth(401, "session_absente", "Aucune session active.");
  }
  await connexion(email, motDePasse);
}

// Change le mot de passe de l'utilisateur connecté : le serveur vérifie
// l'ancien. Ouvert aussi à un compte au mot de passe provisoire. Une session
// neuve est ensuite ouverte avec le nouveau mot de passe, pour que le jeton ne
// porte plus le drapeau `doit_changer_mdp`.
export async function changerMotDePasse(
  motDePasseActuel: string,
  nouveauMotDePasse: string,
): Promise<void> {
  const session = lireSession();
  if (!session) {
    throw new ErreurAuth(401, "session_absente", "Aucune session active.");
  }
  const reponse = await fetch(`${API_BASE_URL}/mot-de-passe/changement`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${session.jeton}`,
    },
    body: JSON.stringify({ ancien: motDePasseActuel, nouveau: nouveauMotDePasse }),
  });
  if (!reponse.ok) {
    throw await lireErreur(reponse);
  }
  try {
    await reconnecterAvec(nouveauMotDePasse);
  } catch {
    // Adresse inconnue du poste : on repart du login, avec le nouveau mot
    // de passe déjà en place.
    oublierJeton();
  }
}

// Jeton d'accès courant, à relire à chaque requête API.
export async function jetonAcces(): Promise<string | null> {
  return lireSession()?.jeton ?? null;
}

// Abonnement aux changements de session (connexion, déconnexion, y compris
// depuis un autre onglet). Appelle tout de suite le callback avec la session
// courante. Retourne la fonction de désabonnement.
export function abonnerSession(callback: (session: Session | null) => void): () => void {
  const relire = () => callback(lireSession());
  const surStockage = (evenement: StorageEvent) => {
    if (evenement.key === null || evenement.key === CLE_JETON) relire();
  };
  window.addEventListener(EVENEMENT_SESSION, relire);
  window.addEventListener("storage", surStockage);
  relire();
  return () => {
    window.removeEventListener(EVENEMENT_SESSION, relire);
    window.removeEventListener("storage", surStockage);
  };
}
