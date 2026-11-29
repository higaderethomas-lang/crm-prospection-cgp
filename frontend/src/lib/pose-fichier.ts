/**
 * Poser un fichier dans les téléchargements, et lire le nom que le serveur
 * lui a donné. Rien d'autre.
 *
 * POURQUOI CE MODULE EXISTE À PART. Ces deux fonctions vivaient
 * dans `telechargement.ts`, qui importe `api-core` et `lib/auth` pour poser
 * l'en-tête `Authorization`. Le PORTAIL PUBLIC en a besoin lui aussi - il
 * sert des PDF, et il doit pouvoir juger un échec au lieu de laisser le
 * navigateur afficher le JSON d'erreur - mais il lui est INTERDIT de
 * dépendre de ces deux modules : la chaîne d'import atteint le client
 * d'authentification, qui touche `localStorage` au chargement, et une webview qui
 * bloque le stockage (Gmail en tête, et le portail s'ouvre justement depuis
 * un mail) rendrait une page blanche au client. La garde est explicite dans
 * `test/api-depot-public.test.ts`, qui fait exploser tout import fautif.
 *
 * Ce module ne connaît donc QUE le DOM. Aucun import, aucune adresse
 * d'API, aucun jeton.
 */

/** Le temps laissé au navigateur pour lire le blob avant de le libérer.
 *  Le téléchargement est engagé au `click()`, mais Chrome lit la source après
 *  coup : révoquer dans la foulée produit un fichier vide. */
export const DELAI_REVOCATION_BLOB_MS = 60_000;

/**
 * Pose un fichier dans les téléchargements. Aucune navigation, aucun onglet.
 *
 * L'ancre est attachée au document avant le clic : Firefox ignore le clic
 * d'un élément détaché.
 *
 * NE S'APPELLE PAS SEULE : les appelants passent par `telechargerDocument`
 * (côté CGP) ou `telechargerReponse` (portail), qui lisent le nom choisi par
 * le serveur. La poser à partir d'un blob fabriqué ailleurs perdrait ce nom
 * en route, et les documents retomberaient sur leur repli.
 */
export function poserFichier(blob: Blob, nom: string): void {
  const url = URL.createObjectURL(blob);
  const lien = document.createElement("a");
  lien.href = url;
  lien.download = nom;
  lien.style.display = "none";
  document.body.appendChild(lien);
  lien.click();
  lien.remove();
  setTimeout(() => URL.revokeObjectURL(url), DELAI_REVOCATION_BLOB_MS);
}

/** Libère l'object URL d'un aperçu sorti du cache (`ApercuPdfDocument`,
 *  `AdminTemplates`). jsdom n'a pas `revokeObjectURL` : la garde évite un
 *  crash de test, jamais une fuite en navigateur. */
export function revoquerUrlObjet(url: string): void {
  if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
}

/**
 * Le nom du fichier tel que le serveur l'a choisi, ou le repli.
 *
 * Lit les deux formes de l'en-tête : `filename*=UTF-8''...` (RFC 5987, celle
 * qui survit aux accents) d'abord, `filename="..."` ensuite. Le serveur écrit
 * la seconde et translittère ses noms, mais un document déposé par un tiers
 * peut arriver avec la première.
 */
export function nomDuFichier(entete: string | null, repli: string): string {
  if (!entete) return repli;
  const etendu = /filename\*=UTF-8''([^;]+)/i.exec(entete);
  if (etendu) {
    try {
      return decodeURIComponent(etendu[1].trim());
    } catch {
      /* En-tête mal encodé : on retombe sur la forme simple. */
    }
  }
  const simple = /filename="?([^";]+)"?/i.exec(entete);
  return simple ? simple[1].trim() : repli;
}

/**
 * Pose le corps d'une réponse DÉJÀ OBTENUE, sous le nom du serveur.
 *
 * L'appelant fait sa requête - avec le jeton d'en-tête côté CGP, avec le
 * jeton d'URL au portail - et juge son échec lui-même. Ici on ne fait que
 * poser, ce qui est exactement ce que les deux surfaces partagent.
 */
export async function telechargerReponse(
  reponse: Response,
  repli: string,
): Promise<void> {
  const blob = await reponse.blob();
  poserFichier(blob, nomDuFichier(reponse.headers.get("Content-Disposition"), repli));
}
