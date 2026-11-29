/**
 * Client d'API du portail public de dépôt de pièces : le SEUL
 * module d'API du front qui parle au serveur SANS authentification.
 *
 * AUCUN import d'api-core ni de lib/auth, et c'est un invariant testé :
 * api-core importe lib/auth, qui touche `localStorage` : dans une
 * webview qui bloque le stockage (Gmail ouvre les liens là-dedans), ce
 * seul import peut rendre la page publique blanche. D'où :
 * - constante d'URL locale (même variable d'environnement qu'api-core,
 *   jamais son module) et `fetch` nu ;
 * - classe d'erreur locale (`ErreurDepotApi`) et son traducteur
 *   (`messageDepot`) : la page publique n'importe pas non plus
 *   `lib/erreurs`, qui dépend d'ApiError ;
 * - de toute façon, aucun jeton de CGP ne doit partir d'ici, et le
 *   portail ne connaît pas /login (le 404 du lien mort se traite sur
 *   place).
 */
import type { ApiErreurCorps } from "@/lib/api-types";
/* JAMAIS `lib/telechargement` : il importe api-core et lib/auth, qui
   touche localStorage : page blanche dans une webview qui bloque le stockage. Le poseur vit à part. */
import { telechargerReponse } from "@/lib/pose-fichier";
import { API_BASE_URL } from "@/lib/url-api";

/** Erreur d'appel du portail : même forme qu'ApiError (status, code,
 *  message, details) sans dépendre d'api-core. */
export class ErreurDepotApi extends Error {
  status: number;
  code: string;
  details?: Record<string, string>;
  /** Refus de conformité au dépôt (422 `piece_refusee`) :
   *  le code du verdict qui a fermé la porte (`cni_expiree`...). Absent
   *  sur toutes les autres erreurs du portail. */
  verdict?: string;

  constructor(
    status: number,
    code: string,
    message: string,
    details?: Record<string, string>,
    verdict?: string,
  ) {
    super(message);
    this.name = "ErreurDepotApi";
    this.status = status;
    this.code = code;
    this.details = details;
    this.verdict = verdict;
  }
}

/** Le serveur a REFUSÉ la pièce : elle n'est pas au
 *  dossier, le client doit en déposer une autre. À distinguer d'une panne
 *  (réseau, 500, Storage), qui se retente avec le MÊME fichier. */
export function estRefusDePiece(e: unknown): boolean {
  return e instanceof ErreurDepotApi && e.code === "piece_refusee";
}

/** Message affichable d'une erreur du portail : le message serveur d'une
 *  ErreurDepotApi (les textes MBK 413/415/429 s'affichent tels quels au
 *  client), le texte par défaut pour tout le reste (panne réseau). */
export function messageDepot(e: unknown, defaut: string): string {
  return e instanceof ErreurDepotApi ? e.message : defaut;
}

/** Message unique du lien mort : le serveur l'envoie sur tout
 *  404, le front s'en sert aussi de repli quand le corps d'un 404 est
 *  illisible. Réservé au lien mort : une panne (réseau, 500, proxy) rend
 *  MESSAGE_CHARGEMENT, sinon le client croirait son lien mort, le CGP
 *  régénérerait et tuerait le lien déjà parti par mail. */
export const MESSAGE_LIEN_INVALIDE =
  "Ce lien n'est plus valable. Contactez votre conseiller, il vous en enverra un nouveau.";

/** Repli des échecs de chargement qui ne sont PAS un lien mort. */
export const MESSAGE_CHARGEMENT =
  "Le chargement n'a pas abouti.";

interface PieceAttendue {
  /** Id du référentiel back des 22 types (spec portail). */
  type: string;
  /** Phrase adressée au client, prête à afficher telle quelle. */
  libelle_client: string;
}

/** Ce que le contrôle de conformité dit AU CLIENT d'une pièce. Le serveur ne rend que
 *  `texte`, prêt à afficher tel
 *  quel : jamais le texte destiné au conseiller, jamais un champ de la
 *  fiche. `gravite` décide de la couleur, pas le front. */
export interface VerdictDepot {
  code: string;
  gravite: "bloquant" | "avertissement" | "information";
  texte: string;
}

export interface PieceRecueDepot {
  /** Ce que vise le retrait par le client. Optionnel
   *  côté type seulement : un corps plus ancien ne porte pas la clé, et la
   *  ligne n'offre alors pas de retrait. */
  id?: string;
  nom_fichier: string;
  type_piece: string | null;
  /** Nom MÉTIER de la pièce : « Justificatif de domicile » là où
   *  le téléphone du client a produit « IMG_4821.jpg ». Le serveur retombe
   *  sur le nom du fichier quand aucun type n'est connu. Optionnel côté
   *  type seulement : un corps plus ancien ne porte pas la clé. */
  libelle_affiche?: string;
  deposee_le: string;
  /** Optionnel côté type seulement : le serveur envoie toujours la clé
   *  (liste vide sans verdict), un corps plus ancien ne la porte pas. */
  verdicts?: VerdictDepot[];
  /** Le type RECONNU de la pièce, en clair, quand il n'est aucune des
   *  pièces demandées : le portail demande « Est-ce une
   *  erreur ? ». Nul quand la pièce est demandée ou que rien n'a été
   *  reconnu. */
  hors_demande?: string | null;
}

/** Les cinq coordonnées de la personne du lien, servies pour être RELUES
 *  plutôt que ressaisies. Clés toujours présentes côté
 *  serveur, valeurs nulles quand le conseiller n'a rien saisi. Cinq champs
 *  et pas un de plus : ni profil, ni score, ni notes, ni état civil. */
export interface CoordonneesDepot {
  email: string | null;
  telephone: string | null;
  adresse: string | null;
  ville: string | null;
  code_postal: string | null;
}

/** L'état du formulaire, et les coordonnées à relire.
 *
 *  PRÉ-REMPLI : la personne n'a qu'à valider, sans double saisie. Ce que
 *  ça coûte, dit et accepté : ce
 *  portail est la seule surface sans compte du produit, et un lien volé
 *  (mail transféré, boîte partagée, téléphone déverrouillé) rend désormais
 *  ces cinq champs en clair. Pas de récapitulatif masqué : le but est que
 *  le client n'ait rien à retaper.
 *
 *  Le champ s'appelait `questionnaire_soumis_le` ; le questionnaire
 *  investisseur ayant quitté le portail pour la fiche, il ne reste que les
 *  coordonnées et le nom le dit. */
interface FormulaireDepot {
  /** Optionnel côté type seulement : un back plus ancien ne sert pas la
   *  clé, le formulaire s'ouvre alors vide. */
  coordonnees?: CoordonneesDepot;
  coordonnees_soumises_le: string | null;
}

export interface VueDepot {
  prenom: string | null;
  pieces_attendues: PieceAttendue[];
  pieces_recues: PieceRecueDepot[];
  formulaire: FormulaireDepot;
}

export interface ReponseDepotPiece {
  recu: boolean;
  /** Même contenu déjà déposé (dédup sha256 côté serveur) : pas de doublon
   *  créé, le client doit le lire « déjà reçue » et non « échec ». */
  deja_presente: boolean;
  /** Ce que le contrôle dit de la pièce ACCEPTÉE : une pièce refusée sort
   *  en erreur 422 `piece_refusee`, jamais ici. */
  verdicts?: VerdictDepot[];
}

/** Corps d'erreur vers ErreurDepotApi, tolérant à un corps hors format
 *  (proxy en HTML, corps vide). Les erreurs du portail sortent en forme
 *  PLATE `{code, message}` : c'est elle qu'on lit d'abord,
 *  les messages MBK (413, 415, 429) s'affichent tels quels au client.
 *  L'enveloppe d'erreur standard reste lue en repli (un proxy ou un middleware qui
 *  répondrait avant l'API). */
async function erreurDeReponse(
  reponse: Response,
  defaut: string,
): Promise<ErreurDepotApi> {
  let corps: unknown;
  try {
    const texte = await reponse.text();
    if (texte) corps = JSON.parse(texte);
  } catch {
    corps = undefined;
  }
  const plate = corps as
    | { code?: string; message?: string; verdict?: string }
    | undefined;
  if (plate?.code && plate?.message) {
    return new ErreurDepotApi(
      reponse.status,
      plate.code,
      plate.message,
      undefined,
      plate.verdict,
    );
  }
  const erreur = (corps as ApiErreurCorps | undefined)?.erreur;
  return new ErreurDepotApi(
    reponse.status,
    erreur?.code ?? "erreur_http",
    erreur?.message ?? defaut,
    erreur?.details,
  );
}

/** État du lien et pièces déjà reçues. Un lien mort (inconnu, expiré,
 *  révoqué) rejette une ErreurDepotApi 404 au message unique ; tout autre échec
 *  garde un message de panne, jamais celui du lien mort. Le jeton vient de
 *  l'URL de la page : encodé par hygiène avant de repartir dans une URL. */
/** Une ligne du DRIVE du client : ce qu'il a déposé, les documents
 *  qui lui sont destinés, les résumés de ses questionnaires validés. */
export interface LigneDriveDepot {
  /** Vocabulaire fermé, décidé par le serveur : `piece`, `document`,
   *  `questionnaire`. C'est lui qui dit de quel magasin la ligne vient. */
  categorie: string;
  id: string;
  libelle: string;
  date: string | null;
}

export async function lireDriveDepot(
  jeton: string,
): Promise<{ elements: LigneDriveDepot[] }> {
  const reponse = await fetch(
    `${API_BASE_URL}/depot/${encodeURIComponent(jeton)}/documents`,
  );
  if (!reponse.ok) {
    throw await erreurDeReponse(
      reponse,
      reponse.status === 404 ? MESSAGE_LIEN_INVALIDE : MESSAGE_CHARGEMENT,
    );
  }
  return (await reponse.json()) as { elements: LigneDriveDepot[] };
}

/** L'adresse de téléchargement d'une ligne. Un LIEN et non un appel : le
 *  portail n'a pas de session à porter, et reconstruire un blob pour un
 *  fichier que le navigateur sait ouvrir n'apporterait rien. */
function urlDriveDepot(jeton: string, ligne: LigneDriveDepot): string {
  return `${API_BASE_URL}/depot/${encodeURIComponent(jeton)}/documents/${
    ligne.categorie
  }/${ligne.id}`;
}

/**
 * Descend une ligne du drive, avec son nom de serveur, et écrit son refus.
 *
 * REMPLACE UN `<a href target="_blank">` qui pointerait l'API en direct,
 * contre la règle « rien ne s'ouvre, rien ne navigue ». Toute réponse
 * non-PDF s'afficherait telle quelle dans l'onglet neuf : un client final
 * lirait `{"code":"questionnaire_indisponible","message": ...}` en texte nu.
 *
 * Le portail est la SEULE surface sans compte du produit : celui qui la lit
 * n'a personne à appeler, et un message de développeur y coûte plus qu'ailleurs.
 */
export async function telechargerDuDriveDepot(
  jeton: string,
  ligne: LigneDriveDepot,
): Promise<void> {
  const reponse = await fetch(urlDriveDepot(jeton, ligne));
  if (!reponse.ok) {
    throw await erreurDeReponse(
      reponse,
      "Ce document n'est pas disponible pour le moment. "
      + "Contactez votre conseiller.",
    );
  }
  await telechargerReponse(reponse, `${ligne.libelle}.pdf`);
}

export async function lireVueDepot(jeton: string): Promise<VueDepot> {
  const reponse = await fetch(`${API_BASE_URL}/depot/${encodeURIComponent(jeton)}`);
  if (!reponse.ok) {
    throw await erreurDeReponse(
      reponse,
      reponse.status === 404 ? MESSAGE_LIEN_INVALIDE : MESSAGE_CHARGEMENT,
    );
  }
  return (await reponse.json()) as VueDepot;
}

/** Dépose un fichier. `typePiece` est le choix facultatif du client dans la
 *  liste des pièces attendues : absent, le champ ne part pas du tout (le
 *  serveur distingue « non typé » d'un id vide). Le navigateur écrit
 *  lui-même la frontière multipart : aucun Content-Type posé à la main. */
export async function deposerPieceDepot(
  jeton: string,
  fichier: File,
  typePiece?: string | null,
): Promise<ReponseDepotPiece> {
  const corps = new FormData();
  corps.append("file", fichier);
  if (typePiece) {
    corps.append("type_piece", typePiece);
  }
  const reponse = await fetch(`${API_BASE_URL}/depot/${encodeURIComponent(jeton)}/pieces`, {
    method: "POST",
    body: corps,
  });
  if (!reponse.ok) {
    // Repli aligné sur le vocabulaire MBK de la ligne de résultat
    // (« cni.pdf : envoi impossible ») : minuscule, il suit le nom du
    // fichier à l'écran.
    throw await erreurDeReponse(reponse, "envoi impossible");
  }
  return (await reponse.json()) as ReponseDepotPiece;
}

/** Le client retire une pièce qu'il a déposée par ce lien.
 *  204 sans corps. 404 `piece_introuvable` (pas une pièce de ce
 *  lien), 404 `lien_invalide` (lien mort), 409 `piece_deja_traitee` (le
 *  conseiller s'en est servi) : le message du serveur s'affiche tel quel. */
export async function retirerPieceDepot(jeton: string, pieceId: string): Promise<void> {
  const reponse = await fetch(
    `${API_BASE_URL}/depot/${encodeURIComponent(jeton)}/pieces/${encodeURIComponent(pieceId)}`,
    { method: "DELETE" },
  );
  if (!reponse.ok) {
    throw await erreurDeReponse(reponse, "Suppression impossible, réessayez.");
  }
}

export interface ReponseFormulaireDepot {
  recu: boolean;
  /** Coordonnées restées vides. */
  champs_manquants: string[];
}

/** Soumet les coordonnées. Un champ laissé vide ne remplace rien côté
 *  serveur. */
export async function soumettreFormulaireDepot(
  jeton: string,
  corps: { coordonnees?: Record<string, string> },
): Promise<ReponseFormulaireDepot> {
  const reponse = await fetch(
    `${API_BASE_URL}/depot/${encodeURIComponent(jeton)}/formulaire`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(corps),
    },
  );
  if (!reponse.ok) {
    throw await erreurDeReponse(reponse, "envoi impossible");
  }
  return (await reponse.json()) as ReponseFormulaireDepot;
}
