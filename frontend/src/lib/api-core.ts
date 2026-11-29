/**
 * Noyau commun des clients d'API du front : URL de base, classe d'erreur,
 * sérialisation de query string et fonction de requête.
 *
 * Il vit ici et non dans `api.ts` pour que chaque périmètre d'API en dispose
 * sans dépendre des autres, et qu'il n'en existe qu'un exemplaire.
 *
 * `ApiError` reste ré-exportée par `api.ts` : c'est de là que les 18 écrans
 * qui l'attrapent l'importent.
 */
import type { ApiErreurCorps } from "@/lib/api-types";
import { jetonAcces } from "@/lib/auth";
import { oublierJeton } from "@/lib/jeton";
import { API_BASE_URL } from "@/lib/url-api";

export { API_BASE_URL };

export class ApiError extends Error {
  status: number;
  code: string;
  details?: Record<string, string>;

  constructor(status: number, code: string, message: string, details?: Record<string, string>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function construireQueryString<T extends object>(params: T): string {
  const query = new URLSearchParams();
  for (const [cle, valeur] of Object.entries(params as Record<string, unknown>)) {
    if (valeur === undefined || valeur === null) continue;
    // Un tableau se répète (`?a=1&a=2`), forme qu'attend FastAPI pour un
    // `list[...]` de query. `set(cle, String(tableau))` aurait envoyé « 1,2 »,
    // une seule valeur que le serveur refuse.
    if (Array.isArray(valeur)) {
      for (const element of valeur) query.append(cle, String(element));
      continue;
    }
    query.set(cle, String(valeur));
  }
  const chaine = query.toString();
  return chaine ? `?${chaine}` : "";
}

/**
 * La query string qui accompagne l'éjection vers `/login`.
 *
 * Deux motifs, deux traitements. Un **compte non provisionné** ne se répare pas
 * en se reconnectant : aucune destination de retour ne lui est utile, il n'y a
 * rien à reprendre. Une **session expirée**, si : l'écran qu'on regardait est
 * toujours là après la reconnexion, et c'est là qu'il faut revenir.
 *
 * Exportée pour être vérifiable sans redéfinir `window.location`.
 */
export function cibleApres401(
  code: string | undefined,
  emplacement: { pathname: string; search?: string } = window.location,
): string {
  if (code === "compte_non_provisionne") return "?motif=compte_non_provisionne";
  const retour = `${emplacement.pathname}${emplacement.search ?? ""}`;
  return `?motif=session_expiree&retour=${encodeURIComponent(retour)}`;
}

export async function requete<T>(chemin: string, options: RequestInit = {}): Promise<T> {
  const jeton = await jetonAcces();
  // Sans jeton, la requête ne part pas : toutes les routes servies par
  // `requete` sont authentifiées. Le jeton absent ou expiré est déjà vu par
  // `GardeAuth`, qui renvoie au login.
  if (!jeton) {
    throw new ApiError(401, "session_absente", "Session expirée. Reconnectez-vous.");
  }
  // Un envoi multipart (dépôt d'un document contractuel) pose lui-même son
  // Content-Type, boundary compris : l'écraser par `application/json` rendrait
  // le corps illisible au serveur.
  const multipart = options.body instanceof FormData;
  const reponse = await fetch(`${API_BASE_URL}${chemin}`, {
    ...options,
    headers: {
      ...(multipart ? {} : { "Content-Type": "application/json" }),
      Authorization: `Bearer ${jeton}`,
      ...options.headers,
    },
  });

  if (reponse.status === 204) {
    return undefined as T;
  }

  // Tolérant aux réponses hors format JSON attendu (proxy en HTML, corps vide) : une
  // erreur réseau ne doit jamais se transformer en TypeError côté client.
  //
  // **Illisible n'est pas vide**. `corps`
  // retombait à `undefined` et, la réponse étant `ok`, la fonction rendait
  // `undefined` : un 200 dont le corps est la page HTML d'un proxy
  // (« 502 Bad Gateway ») vidait une liste sans un toast ni un
  // bandeau, présenté exactement comme un filtre sans résultat. Une réponse
  // qu'on ne sait pas lire est une erreur, pas une réponse vide.
  const texte = await reponse.text();
  let corps: unknown;
  let illisible = false;
  if (texte) {
    try {
      corps = JSON.parse(texte);
    } catch {
      corps = undefined;
      illisible = true;
    }
  }

  if (!reponse.ok) {
    const erreur = (corps as ApiErreurCorps | undefined)?.erreur;
    // Session expirée ou refusée : le jeton est oublié et l'on revient au
    // login, sauf si on y est déjà (éviter la boucle). La destination voyage
    // dans `retour`, que `pages/Login.tsx` relit après la reconnexion.
    if (reponse.status === 401) {
      oublierJeton();
    }
    if (reponse.status === 401 && window.location.pathname !== "/login") {
      window.location.assign(`/login${cibleApres401(erreur?.code)}`);
    }
    throw new ApiError(
      reponse.status,
      erreur?.code ?? "erreur_http",
      erreur?.message ?? `Erreur ${reponse.status}`,
      erreur?.details,
    );
  }

  // Le statut est bon, le corps n'est pas du JSON : on ne sait pas ce que le
  // serveur a répondu. Levée APRÈS la branche d'erreur, qui garde son
  // comportement au mot près - un 500 dont le corps est illisible reste un
  // `erreur_http` portant son statut, c'est ce que les 18 écrans attrapent.
  // Seul le cas « 2xx illisible », qui rendait `undefined` en silence, change.
  if (illisible) {
    throw new ApiError(
      reponse.status,
      "reponse_illisible",
      "La réponse du serveur n'a pas pu être lue. Réessayez dans un instant.",
    );
  }

  return corps as T;
}
