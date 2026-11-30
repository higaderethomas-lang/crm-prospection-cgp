/**
    * Lien de dépôt de pièces, côté CGP : obtenir ou créer,
 * renouveler, lire l'état, révoquer. Le pendant public (la page du client
 * final) vit dans api-depot-public : lui seul parle au serveur sans
 * authentification.
 *
    * Règles serveur à connaître ici : UN SEUL lien vivant
 * par personne, et il se RÉUTILISE. Le POST rend le lien vivant tel quel
 * (ou en crée un s'il n'y en a aucun) ; il ne révoque QUE sur
 * `renouveler: true` (bouton Renouveler de la fiche). Le jeton est
 * relisible : le GET d'état rend le `chemin` du lien vivant, la fiche
 * l'affiche en permanence.
 */
import { requete } from "@/lib/api-core";

/** Un mail de demande de pièces prérempli par le serveur, un par destinataire. */
export interface MailDemande {
  personne_id: string;
  destinataires: string[];
  sujet: string;
  corps: string;
  url: string | null;
}

export interface LienDepotCree {
  /** Le clair du jeton : celui du lien vivant, ou du lien qui vient de
   *  naître. Relisible ensuite par le GET d'état (chemin). */
  jeton: string;
  /** Chemin de la page publique (« /depot/<jeton> »), à composer avec
   *  l'origine du front via `urlPubliqueDepot`. */
  chemin: string;
  /** Le lien meurt par révocation ou après 30 jours sans usage (échéance
   *  glissante). Les liens créés sans échéance (avant la migration 0170)
   *  ont `expire_le` nul. Il n'est lu nulle part au front, mais un type
   *  qui ment finit par être cru. */
  expire_le: string | null;
}

export interface EtatLienDepot {
  etat: "vivant" | "expire" | "aucun";
  cree_le: string | null;
  expire_le: string | null;
  /** Première ouverture par le client, nul tant qu'il n'a pas ouvert. */
  ouvert_le: string | null;
  revocable: boolean;
  /** Chemin public du lien vivant (jeton relisible). Nul hors « vivant »,
   *  ou sur un lien d'avant la migration 0045 (renouveler pour l'afficher). */
  chemin: string | null;
  /** Pièces reçues via le lien (dédup comprise), toutes vies confondues. */
  nb_pieces_recues: number;
  derniere_piece_le: string | null;
  /** Ce que le client doit ENCORE déposer, avec le mot du
   *  cabinet et non la phrase adressée au client. Même définition que la
   *  page publique et que les relances. Vide = rien ne manque.
   *  Optionnel côté type : un back pas encore à jour ne le sert pas. */
  pieces_manquantes?: { type: string; libelle: string }[];
}

/** Obtenir ou créer (POST). `renouveler` : révoque le lien vivant et
 *  le remplace : geste explicite du bouton Renouveler, jamais implicite. */
export function genererLienDepot(
  personneId: string,
  options: { renouveler?: boolean } = {},
): Promise<LienDepotCree> {
  const query = options.renouveler ? "?renouveler=true" : "";
  return requete<LienDepotCree>(
    `/personnes/${personneId}/lien-depot${query}`,
    { method: "POST" },
  );
}

export function etatLienDepot(personneId: string): Promise<EtatLienDepot> {
  return requete<EtatLienDepot>(`/personnes/${personneId}/lien-depot`);
}

/** Le mail prérempli qui envoie le lien vivant au client, les pièces encore attendues
 *  rangées par rubrique. Rien n'est envoyé : l'écran l'ouvre dans le
 *  circuit du mail manuel. 409 `lien_depot_absent` sans lien vivant. */
export function mailLienDepot(personneId: string): Promise<MailDemande> {
  return requete<MailDemande>(`/personnes/${personneId}/lien-depot/mail`);
}

export function revoquerLienDepot(personneId: string): Promise<void> {
  return requete<void>(`/personnes/${personneId}/lien-depot`, {
    method: "DELETE",
  });
}

/** URL complète à donner au client (bouton Copier, corps de mail) : le
 *  serveur rend un chemin, le front le compose avec sa propre origine :
 *  la même page tourne en local, en préprod et en prod sans configuration. */
export function urlPubliqueDepot(chemin: string): string {
  return `${window.location.origin}${chemin}`;
}

/* ─── Pièces choisies par le CGP (migration 0147) ───
   Le conseiller choisit les pièces qu'il demande à son client ; ce choix
   s'actualise directement sur le lien du client. Il remplace, dès que posé,
   le calcul par étape du pipe : portail, relances et bloc de la fiche
   suivent le même choix, sans nouveau lien à renvoyer. */

interface PieceDuReferentiel {
  type: string;
  libelle: string;
  /** Une des pièces que le calcul historique par étape réclamait déjà :
   *  affiché comme repère, pas comme contrainte - le CGP peut décocher une
   *  requise ou cocher n'importe quelle autre pièce. */
  requis: boolean;
}

export interface PiecesDemandees {
  /** Faux : rien n'a encore été posé pour cette personne, `pieces` porte
   *  alors une SUGGESTION (le calcul par étape), pas encore un choix. */
  personnalise: boolean;
  pieces: string[];
  referentiel: PieceDuReferentiel[];
}

export function piecesDemandees(personneId: string): Promise<PiecesDemandees> {
  return requete<PiecesDemandees>(`/personnes/${personneId}/pieces-demandees`);
}

/** Fige le choix (liste vide comprise : « rien à ce client-là » est un
 *  choix, pas une absence de choix). */
export function definirPiecesDemandees(
  personneId: string,
  pieces: string[],
): Promise<PiecesDemandees> {
  return requete<PiecesDemandees>(`/personnes/${personneId}/pieces-demandees`, {
    method: "PUT",
    body: JSON.stringify({ pieces }),
  });
}

/** La dernière soumission du formulaire public, vue de la fiche.
 *  `soumis_le` nul = jamais soumis. */
/* ─── Envoi à la demande du questionnaire investisseur ───
 Le questionnaire ne revient pas en systématique sur le lien de dépôt,
 mais le conseiller peut le POUSSER vers le client d'un bouton, au moment
 qu'il choisit. Ces deux appels n'envoient aucun mail : ils arment (et
 désarment) le formulaire sur le portail. Le mail part par le chemin
 commun. */

/* ─── Propositions issues des pièces déposées ───
   La lecture d'une pièce propose, le CGP tranche : rien ne s'écrit sur la
   personne sans un clic. */

/** Nommer (ou renommer) une pièce déposée. Le portail rend le
   *  typage facultatif : une pièce arrivée « Sans précision » n'est
   *  analysable par rien tant que le conseiller ne l'a pas nommée. */
export function retyperPiece(pieceId: string, typePiece: string): Promise<void> {
  return requete<void>(`/pieces/${pieceId}/type`, {
    method: "PATCH",
    body: JSON.stringify({ type_piece: typePiece }),
  });
}

/** Lance la lecture d'une pièce : lecture déterministe locale puis IA en
 *  second recours ; rend les propositions à trancher. */
export function analyserPiece(
  pieceId: string,
): Promise<{ elements: PropositionPiece[] }> {
  return requete<{ elements: PropositionPiece[] }>(`/pieces/${pieceId}/analyser`, {
    method: "POST",
  });
}

/** Une proposition de la lecture d'une pièce.
 *
 *  `champ` : COLONNE de `personne` (« nom », « date_naissance »,
 *  « code_postal ») ou clé du bilan ; libellé français et section du bilan :
 *  lib/champs-bilan.ts.
 *  `champ_cible` : vrai = l'acceptation écrit la valeur sur la fiche ; une
 *  information sans champ reste stockée, elle ne se montre pas.
 *  `champ` « adresse » : l'adresse du domicile en UNE ligne, rue, code
 *  postal et ville, que la validation remplace ensemble.
 *  `statut` : `proposee` attend un arbitrage ; `acceptee` / `refusee` sont
 *  l'histoire de la pièce, le front ne les montre pas. */
export interface PropositionPiece {
  id: string;
  piece_id: string;
  /** Pièce d'origine : la source affichée au CGP (« lu sur cni.pdf »),
   *  là où une proposition de rendez-vous affiche une citation. */
  nom_fichier: string;
  champ: string;
  champ_cible: boolean;
  valeur: string;
  statut: "proposee" | "acceptee" | "refusee";
  cree_le: string;
  traite_le: string | null;
  /** Ce que la validation remplacera sur la fiche ; nul : case vide, ou une
   *  ligne qui s'ajoute sans rien remplacer. */
  valeur_actuelle?: string | null;
}

export function listerPropositionsPieces(
  personneId: string,
): Promise<{ elements: PropositionPiece[] }> {
  return requete<{ elements: PropositionPiece[] }>(
    `/personnes/${personneId}/propositions-extraction`,
  );
}

/** « Valider » : écrit la valeur lue sur la fiche, en remplaçant celle qui y
 *  est. */
export function accepterPropositionPiece(
  propositionId: string,
): Promise<PropositionPiece> {
  return requete<PropositionPiece>(
    `/propositions-extraction/${propositionId}/accepter`,
    { method: "POST" },
  );
}

/** Refuser ne touche à rien : la valeur reste dans l'histoire de la pièce,
 *  la fiche ne bouge pas. */
export function refuserPropositionPiece(
  propositionId: string,
): Promise<PropositionPiece> {
  return requete<PropositionPiece>(
    `/propositions-extraction/${propositionId}/refuser`,
    { method: "POST" },
  );
}


/* ─── Relance de pièces proposée au CGP ───
   Le lien est resté muet trois jours : le serveur PROPOSE un mail de
   relance, le CGP l'envoie d'un clic. Rien ne part sans ce clic, et le
   corps n'est jamais renvoyé au serveur : l'envoi ne prend aucun corps,
   c'est lui qui rend le mail (un aperçu n'est pas un brouillon éditable). */

/** L'état de la proposition pour une personne. Hors proposition, tout est
 *  nul sauf `proposee` : l'encart ne se rend pas. */
export interface EtatRelanceProposee {
  proposee: boolean;
  /** Jours métier écoulés depuis la naissance du lien de dépôt. */
  jours: number | null;
  lien_cree_le: string | null;
  destinataire: string | null;
  sujet: string | null;
  corps: string | null;
}

/** La ligne posée dans la file des mails programmés par le clic. */
export interface RelanceEnvoyee {
  id: string;
  destinataire: string;
  envoyer_le: string;
}

export function etatRelanceProposee(
  personneId: string,
): Promise<EtatRelanceProposee> {
  return requete<EtatRelanceProposee>(
    `/personnes/${personneId}/relance-proposee`,
  );
}

/** Idempotent côté serveur : deux clics rendent la même ligne, un seul
 *  mail part. 409 `relance_non_proposee` si l'état a changé entre
 *  l'affichage et le clic (pièce déposée, lien révoqué, prospect perdu). */
export function envoyerRelanceProposee(
  personneId: string,
): Promise<RelanceEnvoyee> {
  return requete<RelanceEnvoyee>(
    `/personnes/${personneId}/relance-proposee/envoi`,
    { method: "POST" },
  );
}

/**
 * La relance d'APRÈS-rendez-vous, proposée au CGP. Même forme que la
 * relance de pièces, délibérément : les deux encarts sont jumeaux, seul le
 * déclencheur change (un rendez-vous tenu sans suite, plutôt qu'un lien de
 * dépôt muet).
 */
export interface EtatRelanceApresRdv {
  proposee: boolean;
  /** Jours métier écoulés depuis le rendez-vous tenu. */
  jours: number | null;
  /** Le rendez-vous suivi : il porte l'idempotence côté serveur. */
  rendez_vous_id: string | null;
  rendez_vous_le: string | null;
  destinataire: string | null;
  sujet: string | null;
  corps: string | null;
}

export function etatRelanceApresRdv(
  personneId: string,
): Promise<EtatRelanceApresRdv> {
  return requete<EtatRelanceApresRdv>(
    `/personnes/${personneId}/relance-apres-rdv`,
  );
}

/** Idempotent côté serveur : deux clics rendent la même ligne, un seul mail
 *  part. 409 `relance_non_proposee` si l'état a changé entre l'affichage et
 *  le clic (rendez-vous replanifié, prospect perdu). */
export function envoyerRelanceApresRdv(
  personneId: string,
): Promise<RelanceEnvoyee> {
  return requete<RelanceEnvoyee>(
    `/personnes/${personneId}/relance-apres-rdv/envoi`,
    { method: "POST" },
  );
}
