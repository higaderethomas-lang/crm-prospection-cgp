/**
 * Télécharger un document sans quitter la page.
 *
 * **La règle** : télécharger ne fait rien d'autre que télécharger. Le
 * conseiller reste sur la page, sur le même rendu, et son parcours ne change
 * pas.
 *
 * Le patron à éviter : `window.open("", "_blank")` posé dans le geste de
 * clic, puis `fenetre.location.href = blobUrl`. Un onglet s'ouvre et prend
 * le focus, le PDF s'affiche dedans, et le conseiller quitte l'écran où il
 * travaillait, au milieu de sa saisie. Trois effets de bord de plus :
 *
 * - **le nom du fichier est jeté**. Le serveur nomme pourtant chacun de ses
 *   documents (`bilan-patrimonial-camille-roux-2026-08-25.pdf`, `formats.py`), mais
 *   un `blob:` ne porte aucun `Content-Disposition` : ce qui tombe dans les
 *   téléchargements s'appelle au mieux par un identifiant ;
 * - **Safari** ne rend pas un PDF servi depuis un `blob:` : l'onglet reste
 *   blanc, et le geste paraît cassé ;
 * - un bloqueur de fenêtres surgissantes rend `null` et il faut un
 *   message d'erreur pour l'expliquer.
 *
 * Une ancre `download` n'a aucun de ces défauts : rien ne navigue, rien ne
 * s'ouvre, la page reste exactement où elle est, et le navigateur pose le
 * fichier sous le nom que le serveur a choisi.
 */
import { API_BASE_URL, ApiError } from "@/lib/api-core";
import type { ApiErreurCorps } from "@/lib/api-types";
import { jetonAcces } from "@/lib/auth";
/* `poserFichier` et `nomDuFichier` vivent dans un module SANS import :
   le portail public en a besoin et il lui est interdit de dépendre d'ici
   (voir `pose-fichier.ts`). */
import {
  DELAI_REVOCATION_BLOB_MS, nomDuFichier, poserFichier,
} from "@/lib/pose-fichier";
export { nomDuFichier } from "@/lib/pose-fichier";

/**
 * Récupère un document de l'API avec le jeton, puis le pose dans les
 * téléchargements.
 *
 * `GET` par défaut, `POST` dès qu'un corps est fourni : les documents de
 * proposition se calculent à partir de la simulation postée, ceux qui existent
 * en base se lisent.
 *
 * Rien n'est ouvert avant l'attente, contrairement au patron `window.open`
 * qu'elle remplace : une ancre `download` créée après un `await` n'est bloquée
 * par aucun navigateur, le geste de clic n'a pas à être « tenu ».
 */
async function telechargerDocumentNomme(
  chemin: string,
  options: {
    /** Corps JSON à poster. Absent = requête GET. */
    corps?: unknown;
    /** Nom de repli, si le serveur n'a pas nommé son fichier. */
    repli: string;
    erreur: { code: string; message: string };
  },
): Promise<string> {
  const { corps, repli, erreur } = options;
  const jeton = await jetonAcces();
  const reponse = await fetch(`${API_BASE_URL}${chemin}`, {
    method: corps === undefined ? "GET" : "POST",
    headers: {
      ...(corps === undefined ? {} : { "Content-Type": "application/json" }),
      ...(jeton ? { Authorization: `Bearer ${jeton}` } : {}),
    },
    ...(corps === undefined ? {} : { body: JSON.stringify(corps) }),
  });
  if (!reponse.ok) {
    throw await erreurDeReponse(reponse, erreur);
  }
  const blob = await reponse.blob();
  const nom = nomDuFichier(reponse.headers.get("Content-Disposition"), repli);
  poserFichier(blob, nom);
  // Le nom que le serveur a donné : l'appelant peut le tracer (supports R1 / R2).
  return nom;
}

/** Même geste, sans le nom rendu : la forme que tous les autres documents utilisent. */
export async function telechargerDocument(
  chemin: string,
  options: Parameters<typeof telechargerDocumentNomme>[1],
): Promise<void> {
  await telechargerDocumentNomme(chemin, options);
}

/**
 * Ce que l'onglet montre pendant que le document se charge : son nom en
 * titre, une phrase au centre, le fond crème de l'application.
 *
 * Écrit dans le DOM plutôt que par `document.write` (déconseillé, et il
 * rouvre un flux d'écriture que le blob devra refermer). Silencieux si le
 * navigateur refuse l'accès au document de l'onglet : c'est un confort
 * d'attente, il ne doit jamais empêcher l'ouverture elle-même.
 */
function patienter(onglet: Window, titre?: string): void {
  try {
    onglet.document.title = titre ?? "Document";
    const corps = onglet.document.body;
    if (!corps) return;
    corps.style.cssText =
      "margin:0;display:flex;align-items:center;justify-content:center;"
      + "height:100vh;background:#f7f5f0;color:#6b6b6b;"
      + "font:15px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif";
    corps.textContent = titre ? `Ouverture de ${titre}…` : "Ouverture du document…";
  } catch {
    /* Rien à faire : l'onglet s'ouvrira quand même sur le document. */
  }
}

/**
 * Récupère un document de l'API et l'OUVRE dans un nouvel onglet.
 *
 * Un bouton pour l'afficher ailleurs, un bouton pour le télécharger : les
 * deux gestes coexistent, ils ne se remplacent pas. `window.open` ne doit
 * pas être le SEUL geste, il volerait le focus à chaque téléchargement.
 *
 * L'onglet est ouvert AVANT l'attente et non après : un `window.open`
 * consécutif à un `await` n'est plus rattaché au geste de clic, et tout
 * navigateur le bloque. Il reçoit donc son adresse une fois le blob prêt.
 *
 * DEUX LIMITES CONNUES, héritées du même patron et assumées ici parce que
 * l'ouverture est maintenant un geste EXPLICITE (le conseiller a cliqué
 * « ouvrir », il sait qu'un onglet s'ouvre) :
 *  - Safari ne rend pas toujours un PDF servi depuis un `blob:` ; l'onglet
 *    peut rester blanc, et c'est le bouton « télécharger » qui sert alors ;
 *  - un bloqueur de fenêtres surgissantes rend `null`, d'où le message.
 */
export async function ouvrirDocument(
  chemin: string,
  erreur: { code: string; message: string },
  titre?: string,
): Promise<void> {
  const onglet = window.open("", "_blank");
  if (!onglet) {
    throw new ApiError(
      0,
      "onglet_bloque",
      "Le navigateur a bloqué l'ouverture de l'onglet. Autorisez les fenêtres "
      + "surgissantes, ou utilisez le téléchargement.",
    );
  }
  /* L'ONGLET DIT CE QU'IL ATTEND. Il naît forcément vide -
     `window.open` doit partir dans le geste de clic, avant même que le PDF
     soit demandé - et le conseiller basculerait sinon sur une page blanche
     sans titre, pendant tout l'aller-retour réseau. Deux lignes posées ici
     lui donnent le nom du document et une phrase d'attente ; le blob les
     remplace dès qu'il arrive. */
  patienter(onglet, titre);
  try {
    const jeton = await jetonAcces();
    const reponse = await fetch(`${API_BASE_URL}${chemin}`, {
      headers: jeton ? { Authorization: `Bearer ${jeton}` } : {},
    });
    if (!reponse.ok) throw await erreurDeReponse(reponse, erreur);
    const url = URL.createObjectURL(await reponse.blob());
    onglet.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), DELAI_REVOCATION_BLOB_MS);
  } catch (e) {
    onglet.close();
    throw e;
  }
}

/**
 * Le corps d'erreur de l'API quand le serveur en a écrit un, le message d'appel
 * sinon.
 *
 * Ces routes sont récupérées par `fetch` à la main - elles n'ont pas la
 * lecture de corps que `requete` fait pour tout le reste. Sans elle, un 503
 * `stockage_indisponible` (Storage en maintenance, geste rejouable) arrive au
 * conseiller sous le même message qu'un 500. Tolérante à un corps hors format
 * (proxy en HTML, corps vide) : repli sur le message d'appel.
 */
async function erreurDeReponse(
  reponse: Response,
  defaut: { code: string; message: string },
): Promise<ApiError> {
  let corps: unknown;
  try {
    const texte = await reponse.text();
    if (texte) corps = JSON.parse(texte);
  } catch {
    corps = undefined;
  }
  const erreur = (corps as ApiErreurCorps | undefined)?.erreur;
  return new ApiError(
    reponse.status,
    erreur?.code ?? defaut.code,
    erreur?.message ?? defaut.message,
    erreur?.details,
  );
}
