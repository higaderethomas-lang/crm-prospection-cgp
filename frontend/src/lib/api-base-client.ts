/**
 * Écran Base client : état du dossier réglementaire par client, et pièces
 * justificatives du dossier.
 */
import { API_BASE_URL, ApiError, requete } from "@/lib/api-core";
import type { ApiErreurCorps } from "@/lib/api-types";
import { jetonAcces } from "@/lib/auth";

/* Le rapport d'adéquation est rattaché à une affaire : il se compte, il ne se
   coche pas. `attendues` à zéro veut dire qu'aucune affaire n'est signée,
   donc que rien ne manque. */

/* Les quatre produits phares de l'écran : correspondance exacte avec
   quatre valeurs de l'enum `domaine`, immobilier et santé n'en font pas
   partie. */

/* Les agrégats de l'écran, portés à l'identique par une personne et par la
   ligne qui la réunit à son conjoint : ce qu'on lit sur une ligne
   de foyer est la même grandeur que dans son détail, cumulée. */

/* Ce qu'UNE personne apporte à sa ligne : l'élément servi avant le
   regroupement par foyer, mot pour mot. Sans lui, la somme d'une ligne
   serait un chiffre sans recours. */

/* UNE LIGNE de l'écran : un foyer, ou
   une personne qui n'en a pas. Les agrégats hérités sont les CUMULS des
   membres visibles ; `id` identifie la ligne (le foyer quand il y en a un),
   jamais une personne. Le nom, la photo et le conseiller ne vivent qu'au
   niveau des membres : une ligne de foyer en porte deux. */

/* Tuiles de l'écran. Même population que la liste :
   `nb_foyers` est exactement le nombre de LIGNES de la liste à filtres
   égaux, et `nb_clients` reste un compte de personnes, donc supérieur dès
   qu'un foyer réunit deux clients. */

/* Les tuiles ignorent `page` et `incomplets` : elles disent le partage entre
   complets et incomplets sur tout l'ensemble filtré, elles ne se filtrent pas

/* --- Foyer : rattachement manuel, jamais déduit ------------------------- */

export interface ReponseFoyer {
  foyer_id: string;
}

/** Rattache la personne au foyer de l'autre membre (créé pour les deux s'il
 * n'en a pas). Le geste est manuel et explicite : une personne déjà
 * rattachée ailleurs change de foyer, pas de confirmation côté serveur. */
export function rattacherFoyer(
  personneId: string,
  autrePersonneId: string,
): Promise<ReponseFoyer> {
  return requete<ReponseFoyer>(`/personnes/${personneId}/foyer/rattacher`, {
    method: "POST",
    body: JSON.stringify({ autre_personne_id: autrePersonneId }),
  });
}

/** Un AUTRE membre du foyer. Le statut sert à l'écran : le conjoint d'un
 *  client peut n'être que prospect, et le taire ferait croire à une erreur
 *  de rattachement. */
export interface MembreFoyer {
  id: string;
  prenom: string | null;
  nom: string;
  statut: string;
  /** Le volet COMMUN de la fiche de ce membre porte quelque chose.
   *  C'est ce qui rend le choix lisible (« lequel des deux bilans ? ») et ce
   *  qui signale un bilan conservé. */
  bilan_rempli?: boolean;
}

/** Le foyer d'une personne. `foyer_id` nul = pas de foyer.
 *  `membres` ne contient JAMAIS la personne interrogée, et seulement ceux
 *  que ce conseiller peut voir. */
export interface EtatFoyer {
  foyer_id: string | null;
  membres: MembreFoyer[];
  /** Le membre dont la fiche porte le bilan du foyer
   *  (patrimoine, revenus, charges, fiscalité, objectifs), déduit ou choisi.
   *  Nul sans foyer. Optionnel côté type : un back pas encore à jour ne le
   *  sert pas. */
  bilan_personne_id?: string | null;
  /** Les deux membres avaient chacun un bilan rempli : l'écran doit demander
   *  lequel fait foi. Tant que c'est le cas, chacun garde le sien. */
  choix_bilan_requis?: boolean;
  /** Le volet commun de la personne interrogée, pendant de `bilan_rempli`
   *  sur chaque membre : l'écran a besoin des deux pour poser la question. */
  bilan_rempli?: boolean;
  /** Tous les membres visibles, la personne interrogée COMPRISE, dans
   *  l'ordre fixe du foyer (premier membre, puis ancienneté) : celui du
   *  titre et des pastilles. Optionnel : un back d'avant ne le sert pas. */
  ordre?: MembreFoyer[];
}

/** Désigne le membre dont le bilan devient celui du foyer. L'autre
 *  n'est ni supprimé ni écrasé : il reste sur sa ligne, consultable. */
export function choisirBilanFoyer(
  personneId: string,
  bilanPersonneId: string,
): Promise<EtatFoyer> {
  return requete<EtatFoyer>(`/personnes/${personneId}/foyer/bilan`, {
    method: "PUT",
    body: JSON.stringify({ bilan_personne_id: bilanPersonneId }),
  });
}

export function etatFoyer(personneId: string): Promise<EtatFoyer> {
  return requete<EtatFoyer>(`/personnes/${personneId}/foyer`);
}

/** Le conjoint à CRÉER, quand il n'est pas encore dans la base. Le strict
 *  nécessaire pour le nommer : le reste se remplit
 *  ensuite dans SA fiche, c'est tout l'intérêt d'avoir deux fiches. */
export interface CorpsCreerConjoint {
  civilite?: "M." | "Mme" | null;
  nom: string;
  prenom?: string | null;
  email?: string | null;
  telephone?: string | null;
  /** La date de naissance saisie avec l'union (JJ/MM/AAAA ou ISO) ; illisible, ignorée. */
  date_naissance?: string | null;
}

export interface ReponseConjointCree {
  personne_id: string;
  foyer_id: string;
}

/** Crée le conjoint comme nouveau contact ET le rattache au foyer, en un
 *  seul appel. Le serveur n'ouvre AUCUNE opportunité : le conjoint entre
 *  dans la base comme contact du foyer, pas comme carte de kanban. */
export function creerConjointFoyer(
  personneId: string,
  corps: CorpsCreerConjoint,
): Promise<ReponseConjointCree> {
  return requete<ReponseConjointCree>(`/personnes/${personneId}/foyer/conjoint`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/* --- Sociétés : la personne MORALE -------------------------------------- */

export interface SocieteLiee {
  id: string;
  nom: string;
  statut: string;
  /** La ligne d'audit dont la société est née : c'est elle qui dit, sur la
   *  carte, si la fiche existe déjà. */
  societe_origine_id: string | null;
}

export interface ReponseSocieteCreee {
  personne_id: string;
  dirigeant_id: string;
}

/** Ouvre la fiche d'une SOCIÉTÉ à partir de l'audit de son dirigeant.
 *
 *  Le serveur n'ouvre AUCUNE opportunité (même règle que le conjoint) : la
 *  société existe, elle n'est pas encore une affaire qu'on travaille.
 *
 *  Le nom seul part : tout le reste de la qualification vit dans l'audit du
 *  dirigeant et se relit à la source. */
export function creerSociete(
  personneId: string,
  corps: { nom: string; societe_origine_id?: string },
): Promise<ReponseSocieteCreee> {
  return requete<ReponseSocieteCreee>(`/personnes/${personneId}/societes`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/** Corrige la RAISON SOCIALE d'une fiche société.
 *
 *  UN GESTE, DEUX ÉCRITURES côté serveur : la ligne CRM de la morale et la
 *  ligne de l'audit du dirigeant dont elle est née. Après succès, les deux
 *  fiches sont périmées en cache - celle de la société ET celle du
 *  dirigeant, qui affiche la ligne d'audit. */
export function renommerSociete(societeId: string, nom: string): Promise<void> {
  return requete<void>(`/societes/${societeId}`, {
    method: "PATCH",
    body: JSON.stringify({ nom }),
  });
}

/** Supprime une fiche SOCIÉTÉ créée par erreur, physique comprise.
 *  Le nom garde « societe » : c'est la MÊME route, et la renommer
 *  toucherait ses six appelants sans rien apprendre à personne.
 *  Une fiche qui porte une trace opposable (affaire,
 *  contrôle LCB-FT...) est ARCHIVÉE au lieu d'être refusée : même 204,
 *  `apercuSuppression` dit d'avance lequel des deux. Restent trois 409 :
 *  `gel_a_lever`, `dirige_une_societe`, `porte_le_bilan_du_foyer`. */
export function supprimerSociete(societeId: string): Promise<void> {
  return requete<void>(`/personnes/${societeId}`, { method: "DELETE" });
}

/** Ce que la suppression ferait. Compteurs non nuls
 *  seulement. */
export interface ApercuSuppression {
  mode: "suppression" | "archivage";
  /** Suppression : ce qui part (`rendez_vous`, `opportunites`,
   *  `potentiels`, `interactions`, `pieces`, `questionnaires`,
   *  `mails_programmes`). Vide en archivage. */
  supprimes: Record<string, number>;
  /** Archivage : les traces conservées (`affaires`, `propositions`,
   *  `documents`, `reservations`, `pieces_deposees`, `controles_lcbft`,
   *  `criblage`, `societes_archivees`). Vide en suppression. */
  conserves: Record<string, number>;
  /** Le 409 que le geste rendrait, dit d'avance. */
  refus: { code: string; message: string; details: Record<string, unknown> | null } | null;
}

export function apercuSuppression(personneId: string): Promise<ApercuSuppression> {
  return requete<ApercuSuppression>(`/personnes/${personneId}/suppression`);
}

/** Les sociétés dont cette personne est le dirigeant : la moitié « retour »
 *  de la double liaison. */
export function listerSocietes(personneId: string): Promise<SocieteLiee[]> {
  return requete<SocieteLiee[]>(`/personnes/${personneId}/societes`);
}

/** Une société déjà dans l'outil, proposée à la saisie d'une dénomination. */
export interface SocieteRattachable { id: string; nom: string; statut: string }

export function chercherSocietesRattachables(
  personneId: string, q: string,
): Promise<SocieteRattachable[]> {
  return requete<SocieteRattachable[]>(
    `/personnes/${personneId}/societes-rattachables?q=${encodeURIComponent(q)}`,
  );
}

/** Rattache cette personne à une société existante : le serveur écrit la ligne
 *  de son bilan, à relire ensuite. */
export function rattacherSociete(
  personneId: string, societeId: string, corps: { role: string; parts: string },
): Promise<unknown> {
  return requete<unknown>(`/personnes/${personneId}/societes/rattacher`, {
    method: "POST",
    body: JSON.stringify({ societe_id: societeId, ...corps }),
  });
}

/** Remet la société au bilan de son dirigeant quand sa ligne d'audit n'y est
 *  plus : qualification, exercices et
 *  objectifs de l'entreprise y vivent. */
export function remettreLigneAudit(societeId: string): Promise<unknown> {
  return requete<unknown>(`/societes/${societeId}/ligne-audit`, { method: "POST" });
}

/** Une société dont cette personne est bénéficiaire effectif : l'autre sens
 *  de la liaison, celui qui rend la bascule lisible depuis SA fiche. */
export interface SocieteBeneficiaire {
  id: string;
  nom: string;
  statut: string;
  part_detenue: string | null;
  est_signataire: boolean;
}

export function listerSocietesBeneficiaire(
  personneId: string,
): Promise<SocieteBeneficiaire[]> {
  return requete<SocieteBeneficiaire[]>(
    `/personnes/${personneId}/societes-beneficiaire`,
  );
}

/** Retire la personne de son foyer. Idempotent côté serveur (204, jamais
 * 404 à rejouer) : l'appartenance est un attribut, pas une ressource. */
export function detacherFoyer(personneId: string): Promise<void> {
  return requete<void>(`/personnes/${personneId}/foyer`, { method: "DELETE" });
}

/* --- Bénéficiaires effectifs d'une personne morale --------------------- */

/** Un bénéficiaire effectif vu depuis la fiche de sa société.
 *
 *  `id` est celui de la LIAISON (ce que le PATCH et le DELETE visent) ;
 *  `personne_id` celui de la personne, qui vit sa propre vie et garde sa
 *  fiche si on la détache.
 *
 *  Les montants arrivent en chaîne : `Numeric` côté serveur se sérialise en
 *  texte pour ne rien perdre en route, comme partout ailleurs dans l'API. */
export interface BeneficiaireLie {
  id: string;
  personne_id: string;
  civilite: string | null;
  nom: string;
  prenom: string | null;
  email: string | null;
  telephone: string | null;
  date_naissance: string | null;
  statut: string;
  nature: string;
  part_detenue: string | null;
  /** La détention directe lue à l'audit du dirigeant : affichée
   *  quand rien n'est saisi, jamais pré-remplie dans la correction. */
  part_auditee?: string | null;
  est_signataire: boolean;
}

/** Le bénéficiaire effectif à CRÉER : les sept champs du feuillet assureur.
 *  Le serveur ouvre sa fiche HORS PIPE, aucune opportunité (même règle que
 *  le conjoint du foyer). */
export interface CorpsCreerBeneficiaire {
  civilite?: "M." | "Mme" | null;
  nom: string;
  prenom?: string | null;
  email?: string | null;
  telephone?: string | null;
  date_naissance?: string | null;
  pays_naissance?: string | null;
  part_detenue?: string | null;
}

export interface ReponseBeneficiaireCree {
  personne_id: string;
  beneficiaire_id: string;
}

export function listerBeneficiaires(
  societeId: string,
): Promise<BeneficiaireLie[]> {
  return requete<BeneficiaireLie[]>(`/personnes/${societeId}/beneficiaires`);
}

export function creerBeneficiaire(
  societeId: string, corps: CorpsCreerBeneficiaire,
): Promise<ReponseBeneficiaireCree> {
  return requete<ReponseBeneficiaireCree>(
    `/personnes/${societeId}/beneficiaires`,
    { method: "POST", body: JSON.stringify(corps) },
  );
}

/** Rattache une personne DÉJÀ en base. Chemin distinct de la création :
 *  deux gestes, deux refus. */
export function rattacherBeneficiaire(
  societeId: string, personneId: string, partDetenue?: string | null,
): Promise<ReponseBeneficiaireCree> {
  return requete<ReponseBeneficiaireCree>(
    `/personnes/${societeId}/beneficiaires/rattacher`,
    {
      method: "POST",
      body: JSON.stringify({
        personne_id: personneId, part_detenue: partDetenue ?? null,
      }),
    },
  );
}

export function corrigerBeneficiaire(
  beneficiaireId: string, partDetenue: string | null,
): Promise<BeneficiaireLie> {
  return requete<BeneficiaireLie>(`/beneficiaires/${beneficiaireId}`, {
    method: "PATCH",
    body: JSON.stringify({ part_detenue: partDetenue }),
  });
}

/* Le choix RÉEL du support de remise (migration 0153) :
   "papier", "electronique", ou null tant qu'il n'a jamais été recueilli. Le
   DER (`der._section_communication`) affirmait jusqu'ici un choix
   électronique en dur pour tout client. */

/** Détache la LIAISON, jamais la personne : elle porte peut-être déjà un
 *  dossier, des rendez-vous, un journal. */
export function detacherBeneficiaire(beneficiaireId: string): Promise<void> {
  return requete<void>(`/beneficiaires/${beneficiaireId}`, {
    method: "DELETE",
  });
}

/** Désigne qui signe pour la société. `null` retire la désignation. */
export function designerSignataire(
  societeId: string, personneId: string | null,
): Promise<{ signataire_id: string | null }> {
  return requete<{ signataire_id: string | null }>(
    `/personnes/${societeId}/signataire`,
    { method: "PUT", body: JSON.stringify({ personne_id: personneId }) },
  );
}

/* --- Pièces justificatives du dossier ----------------------------------- */

export type TypePiece =
  | "piece_identite"
  | "justificatif_domicile"
  | "rib"
  | "avis_imposition"
  | "autre";

export const LIBELLES_TYPE_PIECE: Record<TypePiece, string> = {
  piece_identite: "Pièce d'identité",
  justificatif_domicile: "Justificatif de domicile",
  rib: "RIB",
  avis_imposition: "Avis d'imposition",
  autre: "Autre",
};

/* Socle de conformité des pièces. `code` est l'identité STABLE de
   la règle : c'est sur lui et sur `gravite` que le front décide, JAMAIS sur
   le texte (reformuler un libellé ressusciterait sinon les alertes
   écartées). `texte_client` est la phrase adressée
   au client final ; elle n'a rien à faire sur cet écran, qui est celui du
   conseiller. */
export type GraviteVerdict = "bloquant" | "avertissement" | "information";

export interface VerdictPiece {
  code: string;
  gravite: GraviteVerdict;
  texte_cgp: string;
  texte_client: string | null;
  champ: string | null;
  calcule_le: string;
}

export interface Piece {
  id: string;
  type: TypePiece;
  nom_fichier: string;
  taille_octets: number;
  mime: string;
  televerse_le: string;
  televerse_par_nom: string | null;
  /* Portail de dépôt : origine client et type du référentiel des 22
     pièces. Optionnels : les réponses d'un back antérieur au portail
     restent valides, l'affichage retombe alors sur le type grossier. */
  deposee_par_client?: boolean;
  type_piece?: string | null;
  /* Nom MÉTIER de la pièce, calculé par le serveur : le mot du
     référentiel quand le type est connu, le nom du fichier sinon.
     C'est le titre de la ligne ; `nom_fichier` reste affiché en second,
     le fichier n'étant jamais renommé. Optionnel : absent, la ligne retombe
     sur le référentiel servi (`listerTypesPieceDepot`), puis sur l'id. */
  libelle_affiche?: string;
  /* Conformité. Mêmes raisons d'être optionnels. ATTENTION :
     `analyse_le` nul et `verdicts` vide ne disent PAS la même chose. Nul =
     pièce jamais contrôlée (rien n'a été vérifié : photo, PDF scanné, back
     antérieur) ; posé + liste vide = contrôlée, aucune détection n'a rien
     levé. Ce second cas se lit « aucune anomalie détectée » et pas « rien à
     signaler » : les règles qui existent pour ce type de pièce se sont
     tues, ce n'est pas le document qui a été vérifié. Afficher
     « conforme » sur une pièce jamais lue serait exactement le défaut que
     ce socle corrige. */
  verdicts?: VerdictPiece[];
  analyse_le?: string | null;
}

export interface ListePieces {
  elements: Piece[];
}

export function listerPieces(personneId: string): Promise<ListePieces> {
  return requete<ListePieces>(`/personnes/${personneId}/pieces`);
}

/** Une entrée du référentiel des pièces du dossier client. */
export interface TypePieceDepot {
  id: string;
  libelle: string;
  libelle_client: string;
  requis: boolean;
}

/** Le référentiel des pièces, source unique côté serveur (aucune copie
 *  côté front). */
export function listerTypesPieceDepot(): Promise<{ elements: TypePieceDepot[] }> {
  return requete<{ elements: TypePieceDepot[] }>("/referentiel/pieces-depot");
}

export function supprimerPiece(pieceId: string): Promise<void> {
  return requete<void>(`/pieces/${pieceId}`, { method: "DELETE" });
}

/* Plafond métier, même valeur que `TAILLE_MAX_PIECE_OCTETS` côté API
 * (backend/app/routers/base_client.py). Au-delà de 12 000 000 octets de corps
 * HTTP total, le proxy coupe la connexion en 413 sans corps JSON, avant même
 * l'API (deux plafonds, deux régimes) : un fichier déjà
 * au-dessus du plafond métier n'a donc jamais intérêt à partir, quelle que
 * soit sa taille exacte au-delà. */
export const TAILLE_MAX_PIECE_OCTETS = 10 * 1024 * 1024;

/** Corps d'erreur de l'API -> `ApiError`, repris à la lettre d'`erreurDeReponse`
 * (api-reglementaire.ts) : ces deux routes sont appelées par `fetch` à la
 * main (jeton, FormData ou blob), elles n'ont pas la lecture de corps que
 * `requete` fait pour tout le reste. Tolérant à un corps hors format (proxy
 * en HTML, corps vide, 413 du proxy sans JSON) : repli sur le message par
 * défaut. */
export async function erreurDeReponse(reponse: Response, defaut: string): Promise<ApiError> {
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
    erreur?.code ?? "erreur_http",
    erreur?.message ?? defaut,
    erreur?.details,
  );
}

/** Téléverse une pièce, `multipart/form-data` : le corps est un
 * `FormData`, jamais de `Content-Type` posé à la main, le navigateur doit
 * écrire lui-même la frontière multipart. `requete` (api-core) impose
 * `Content-Type: application/json` en dur, donc cet appel passe par `fetch`
 * à la main, sur le patron des documents réglementaires.
 *
 * Le refus local des fichiers de plus de 10 Mo est à la
 * charge de l'appelant (`PiecesDossierSection`, contre
 * `TAILLE_MAX_PIECE_OCTETS`), avant même d'appeler cette fonction : cette
 * fonction reste un aller-retour réseau pur, comme ses voisines, sans
 * logique métier dupliquée à deux endroits. Le contrôle serveur reste la
 * seule autorité. */
export async function televerserPiece(
  personneId: string,
  type: TypePiece,
  fichier: File,
  /** Le type FIN du référentiel, celui que la fiche affiche et que
   *  l'analyse lit. Omis = « à détecter » : la lecture au dépôt classera la
   *  pièce elle-même.
   *
   *  Sans lui, l'enum grossier partirait seul :
   *  le conseiller choisissait « Avis d'imposition » au dépôt et sa pièce
   *  s'affichait « Sans type » juste après. Pire que l'affichage, la
   *  campagne de relances du client ne s'éteignait pas (elle se juge sur le
   *  type fin), et le portail continuait de réclamer une pièce déjà là. */
  typePiece?: string,
): Promise<Piece> {
  const corps = new FormData();
  corps.append("type", type);
  corps.append("fichier", fichier);
  if (typePiece) corps.append("type_piece", typePiece);
  const jeton = await jetonAcces();
  const reponse = await fetch(`${API_BASE_URL}/personnes/${personneId}/pieces`, {
    method: "POST",
    headers: jeton ? { Authorization: `Bearer ${jeton}` } : {},
    body: corps,
  });
  if (!reponse.ok) {
    throw await erreurDeReponse(reponse, "Erreur lors du dépôt de la pièce.");
  }
  return (await reponse.json()) as Piece;
}

/* Délai avant libération de l'URL du blob, même valeur que le téléchargement
 * commun (`lib/telechargement.ts`) : l'onglet doit avoir eu le temps de charger
 * le contenu, une révocation immédiate le laisse blanc. */
const DELAI_REVOCATION_BLOB_MS = 60_000;

/** Récupère le binaire d'une pièce avec le jeton d'authentification et
 * l'ouvre dans un nouvel onglet (Blob local, jamais une URL publique) :
 * **Celle-ci OUVRE, et c'est voulu** : son bouton dit « Ouvrir ». Ce qui dit
 * « télécharger » passe par `lib/telechargement.ts`.
 *
 * L'onglet est ouvert de façon synchrone, dans le geste utilisateur, puis
 * navigue vers le blob : appelé après un `await`, `window.open` est annulé
 * sans message par les bloqueurs de fenêtres (Safari par défaut, Firefox
 * selon réglage) et le CGP ne voit jamais sa pièce. */
export async function ouvrirPiece(piece: Piece): Promise<void> {
  const fenetre = window.open("", "_blank");
  try {
    const jeton = await jetonAcces();
    const reponse = await fetch(`${API_BASE_URL}/pieces/${piece.id}/contenu`, {
      headers: jeton ? { Authorization: `Bearer ${jeton}` } : {},
    });
    if (!reponse.ok) {
      throw await erreurDeReponse(reponse, "Erreur d'ouverture de la pièce.");
    }
    const blob = await reponse.blob();
    if (!fenetre) {
      throw new ApiError(
        0,
        "fenetre_bloquee",
        "Ouverture de la pièce bloquée par le navigateur : autorisez les fenêtres surgissantes pour ce site.",
      );
    }
    const url = URL.createObjectURL(blob);
    fenetre.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), DELAI_REVOCATION_BLOB_MS);
  } catch (e) {
    fenetre?.close();
    throw e;
  }
}
