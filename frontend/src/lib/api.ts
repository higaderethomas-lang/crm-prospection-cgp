/**
 * Client d'API unique du front. Une fonction par endpoint, paramètres et
 * formes alignés sur api-types.ts.
 */
import type {
  ActionPropositionTranscript,
  AnalyseRendezVousReponse,
  PropositionExtraction,
  PropositionTranscript,
  ChangerEtapeCorps,
  CreerPotentielsCorps,
  ElementRecherche,
  KanbanReponse,
  PatchPotentielCorps,
  PotentielLigne,
  PotentielsReponse,
  SignerProspectCorps,
  CreerInteractionCorps,
  AppelLead,
  CreerLeadCorps,
  EnregistrerAppelCorps,
  CreerProspectCorps,
  DetailMailJournal,
  ElementRendezVous,
  EntreeJournal,
  EtapeOpportunite,
  FichePatrimoniale,
  FiltresEquipe,
  ImporterLeadsCorps,
  ImporterLeadsReponse,
  LigneDoublon,
  ReponseDoublons,
  Interaction,
  Lead,
  ListeElements,
  Ordre,
  ParametresPagination,
  Periode,
  PatchLeadCorps,
  NoShowCorps,
  MettreEnPauseCorps,
  PerdreProspectCorps,
  PromouvoirLeadCorps,
  Prospect,
  ReferentielCabinet,
  ReferentielConseiller,
  ReassignationConseillerReponse,
  ReferentielReseau,
  ReponsePaginee,
  StatsProspection,
  StatutLead,
} from "@/lib/api-types";

/* Noyau commun aux quatre clients d'API : api-core.ts. `ApiError` est
   ré-exportée ici, c'est de `@/lib/api` que les écrans l'importent. */
import { construireQueryString, requete } from "@/lib/api-core";
import { telechargerDocument } from "@/lib/telechargement";
export { API_BASE_URL, ApiError, requete } from "@/lib/api-core";

/* Écran Leads */

export type TriLeads =
  | "prenom"
  | "nom"
  | "telephone"
  | "email"
  | "conseiller_nom"
  // Les colonnes du fichier de phoning.
  | "entreprise"
  | "entreprise_ca"
  | "entreprise_resultat"
  | "statut_lead"
  | "statut_lead_depuis"
  | "created_at"
  | "updated_at";

// Période : date d'arrivée du lead.
export interface ParametresListerLeads extends ParametresPagination, FiltresEquipe, Periode {
  archive?: boolean;
  statut_lead?: StatutLead;
  recherche?: string;
  relance_avant?: string;
  tri?: TriLeads;
  ordre?: Ordre;
  /** Gestion des leads : les siens, le pot commun (sans
   *  conseiller), ou les attribués. */
  vue?: VueLeads;
}

type VueLeads = "mes_leads" | "pot_commun" | "attribues";

export function listerLeads(params: ParametresListerLeads = {}): Promise<ReponsePaginee<Lead>> {
  return requete<ReponsePaginee<Lead>>(`/leads${construireQueryString(params)}`);
}

export function statsProspection(
  params: FiltresEquipe & Periode & { base?: "cohorte" | "activite" } = {},
): Promise<StatsProspection> {
  return requete<StatsProspection>(`/crm/stats/prospection${construireQueryString(params)}`);
}

/* Gestion des leads du cabinet (Mon cabinet) */

export function creerLead(corps: CreerLeadCorps): Promise<Lead> {
  return requete<Lead>(`/leads`, { method: "POST", body: JSON.stringify(corps) });
}

/* Journal d'appels */

export async function listerAppelsLead(id: string): Promise<AppelLead[]> {
  const r = await requete<{ elements: AppelLead[] }>(`/leads/${id}/appels`);
  return r.elements;
}

export function enregistrerAppelLead(id: string, corps: EnregistrerAppelCorps): Promise<Lead> {
  return requete<Lead>(`/leads/${id}/appels`, { method: "POST", body: JSON.stringify(corps) });
}

export function annulerDernierAppelLead(id: string): Promise<Lead> {
  return requete<Lead>(`/leads/${id}/appels/dernier`, { method: "DELETE" });
}

export function modifierLead(id: string, corps: PatchLeadCorps): Promise<Lead> {
  return requete<Lead>(`/leads/${id}`, { method: "PATCH", body: JSON.stringify(corps) });
}

export function listerInteractions(personneId: string): Promise<ListeElements<Interaction>> {
  return requete<ListeElements<Interaction>>(`/personnes/${personneId}/interactions`);
}

export function ajouterInteraction(
  personneId: string,
  corps: CreerInteractionCorps,
): Promise<Interaction> {
  return requete<Interaction>(`/personnes/${personneId}/interactions`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

export function listerJournal(
  personneId: string,
  params: ParametresPagination = {},
): Promise<ReponsePaginee<EntreeJournal>> {
  return requete<ReponsePaginee<EntreeJournal>>(
    `/personnes/${personneId}/journal${construireQueryString(params)}`,
  );
}

/** Le journal ENTIER en CSV (exportable en cas de
 *  contrôle). Fetch authentifié, comme l'export de la Base client. */
export async function exporterJournal(personneId: string): Promise<void> {
  await telechargerDocument(`/personnes/${personneId}/journal/export`, {
    repli: "journal.csv",
    erreur: {
      code: "export_indisponible",
      message: "L'export n'a pas pu être téléchargé.",
    },
  });
}

/** Le contenu réellement envoyé d'une ligne « Mail envoyé ». Lu à la
 *  demande, jamais avec la liste : un corps de mail pèse plusieurs Ko. */
export function lireMailJournal(
  personneId: string,
  mailId: string,
): Promise<DetailMailJournal> {
  return requete<DetailMailJournal>(
    `/personnes/${personneId}/journal/mails/${mailId}`,
  );
}

export function importerLeads(corps: ImporterLeadsCorps): Promise<ImporterLeadsReponse> {
  return requete<ImporterLeadsReponse>(`/leads/import`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/** Les doublons d'une liste de personnes à créer, sans
 *  rien écrire. Sert l'aperçu de l'import et les modales d'ajout.
 *  `cabinetId` : le cabinet où la personne entrera, quand l'écran le choisit
 *  (un autre cabinet, c'est une autre relation client). */
export function verifierDoublons(
  lignes: LigneDoublon[],
  cabinetId?: string,
): Promise<ReponseDoublons> {
  return requete<ReponseDoublons>(`/crm/doublons`, {
    method: "POST",
    body: JSON.stringify({ lignes, ...(cabinetId ? { cabinet_id: cabinetId } : {}) }),
  });
}

/* Écrans Prospects et Pipe (kanban) */

export type TriProspects =
  | "prenom"
  | "nom"
  | "telephone"
  | "conseiller_nom"
  | "etape"
  | "montant_pu"
  | "montant_pp_annualise"
  | "montant_ps"
  | "date_prochain_rdv";

// Période : entrée dans le pipe.
export interface ParametresListerProspects extends ParametresPagination, FiltresEquipe, Periode {
  etape?: EtapeOpportunite;
  // Seulement les prospects dont la dernière opportunité est perdue. Une
  // personne SANS opportunité (conjoint créé depuis un foyer) n'en fait pas
  // partie.
  perdus?: boolean;
  // La population voisine, disjointe des perdus.
  en_pause?: boolean;
  // Celles qui n'ont JAMAIS eu d'opportunité (conjoint de foyer, société
  // créée depuis la fiche). Ni perdues, ni en pause : jamais entrées.
  hors_pipe?: boolean;
  // Les dossiers signés : sortis du pipe après Rsign, gagnés.
  signes?: boolean;
  // Le complément des quatre, la vue par défaut de
  // l'onglet. Ce qui n'est pas dans le pipe ne s'y voit qu'en cliquant sur
  // son filtre.
  actifs?: boolean;
  recherche?: string;
  tri?: TriProspects;
  ordre?: Ordre;
}

export function listerProspects(
  params: ParametresListerProspects = {},
): Promise<ReponsePaginee<Prospect>> {
  return requete<ReponsePaginee<Prospect>>(`/prospects${construireQueryString(params)}`);
}

export interface ParametresKanban extends FiltresEquipe, Periode {
  recherche?: string;
}

export function kanban(params: ParametresKanban = {}): Promise<KanbanReponse> {
  return requete<KanbanReponse>(`/crm/kanban${construireQueryString(params)}`);
}

export function promouvoirLead(id: string, corps: PromouvoirLeadCorps): Promise<Prospect> {
  return requete<Prospect>(`/leads/${id}/promotion`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

export function changerEtape(id: string, corps: ChangerEtapeCorps): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${id}/etape`, {
    method: "PATCH",
    body: JSON.stringify(corps),
  });
}

export function creerProspect(corps: CreerProspectCorps): Promise<Prospect> {
  return requete<Prospect>(`/prospects`, { method: "POST", body: JSON.stringify(corps) });
}

export function listerPotentiels(personneId: string): Promise<PotentielsReponse> {
  return requete<PotentielsReponse>(`/personnes/${personneId}/potentiels`);
}

// 201 {"elements": [lignes créées]}, même enveloppe que les autres listes non
// paginées.
export function creerPotentiels(
  personneId: string,
  corps: CreerPotentielsCorps,
): Promise<ListeElements<PotentielLigne>> {
  return requete<ListeElements<PotentielLigne>>(`/personnes/${personneId}/potentiels`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

export function modifierPotentiel(id: string, corps: PatchPotentielCorps): Promise<PotentielLigne> {
  return requete<PotentielLigne>(`/potentiels/${id}`, {
    method: "PATCH",
    body: JSON.stringify(corps),
  });
}

export function supprimerPotentiel(id: string): Promise<void> {
  return requete<void>(`/potentiels/${id}`, { method: "DELETE" });
}

/** Marque signé (gagné) un dossier en Rsign : il sort du pipe et se retrouve
 *  sous le filtre « Signés » de la liste Prospects. */
export function signerProspect(id: string, corps: SignerProspectCorps): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${id}/signature`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/** Ouvre une PREMIÈRE opportunité à l'étape choisie, pour une
 *  personne qui n'en a jamais eu (conjoint de foyer, société).
 *
 *  Distinct de `reactiverProspect`, qui ANNULE une sortie : ici il n'y a
 *  rien à annuler. La date est facultative - on range une personne à son
 *  étape sans forcément savoir quand on la reverra. */
export function faireEntrerDansLePipe(
  personneId: string,
  corps: { etape: EtapeOpportunite; date_rdv?: string; heure_rdv?: string },
): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${personneId}/entree-pipe`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

export function reactiverProspect(id: string): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${id}/reactivation`, { method: "POST" });
}

export function listerRendezVousPersonne(
  personneId: string,
): Promise<ListeElements<ElementRendezVous>> {
  return requete<ListeElements<ElementRendezVous>>(`/personnes/${personneId}/rendez-vous`);
}

/* « Reporter » sur la ligne d'un rendez-vous planifié de la fiche. Rend le
   nouveau rendez-vous, nommé « bis ». Un rendez-vous naît du pipe : pas de
   création depuis la fiche. */
export function reporterRendezVous(
  id: string,
  corps: { date_rdv: string; heure_rdv: string | null },
): Promise<ElementRendezVous> {
  return requete<ElementRendezVous>(`/rendez-vous/${id}/report`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/* Corriger ou compléter le compte rendu depuis la fiche. */
export function modifierCommentaireRendezVous(
  id: string,
  commentaire: string | null,
): Promise<ElementRendezVous> {
  return requete<ElementRendezVous>(`/rendez-vous/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ commentaire }),
  });
}

/* Renommer le rendez-vous, même sémantique que le compte rendu (blanc
   efface). */
export function renommerRendezVous(
  id: string,
  titre: string | null,
): Promise<ElementRendezVous> {
  return requete<ElementRendezVous>(`/rendez-vous/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ titre }),
  });
}

/* Annuler un rendez-vous hors pipe (appel,
   autre) posé par erreur ou finalement décommandé - aucune suppression,
   422 `type_non_annulable` côté back sur un type d'étape du pipe. */
export function annulerRendezVous(id: string): Promise<ElementRendezVous> {
  return requete<ElementRendezVous>(`/rendez-vous/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ statut: "annule" }),
  });
}

export function reporterRdv(
  id: string,
  corps: { date_rdv: string; heure_rdv: string | null },
): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${id}/rdv/report`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

// 204 sans corps ; consommé par le bouton "Marquer perdu" de la carte
// kanban. Motif requis (enum), issue (definitive/report) et commentaire
// requis.
export function perdreProspect(id: string, corps: PerdreProspectCorps): Promise<void> {
  return requete<void>(`/prospects/${id}/perte`, {
    method: "PATCH",
    body: JSON.stringify(corps),
  });
}

// La sortie du pipe qui n'est pas une perte. Rend la
// ligne à jour, contrairement à la perte qui répond 204 : l'appelant en a
// besoin pour afficher la date de relance sans attendre le rafraîchissement.
export function mettreEnPauseProspect(
  id: string, corps: MettreEnPauseCorps,
): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${id}/pause`, {
    method: "PATCH",
    body: JSON.stringify(corps),
  });
}

// Le lapin. Le dernier RDV planifié passe non_honore avec son motif,
// le prospect reste dans le pipe à son étape.
export function declarerNoShow(id: string, corps: NoShowCorps): Promise<Prospect> {
  return requete<Prospect>(`/prospects/${id}/rdv/no-show`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/* Écran Clients */

type TriClients =
  | "prenom"
  | "nom"
  | "conseiller_nom"
  | "telephone"
  | "email"
  | "montant_pu"
  | "montant_pp_annualise"
  | "montant_ps"
  | "nb_affaires"
  | "derniere_signature_le"
  | "ca_estime";

export interface ParametresListerClients extends ParametresPagination, FiltresEquipe {
  recherche?: string;
  tri?: TriClients;
  ordre?: Ordre;
}

export interface ParametresStatsClients extends FiltresEquipe {
  recherche?: string;
}

/* Écran Affaires */

type TriAffaires =
  | "date_signature"
  | "personne_nom"
  | "conseiller_producteur_nom"
  | "assureur"
  | "produit"
  | "montant_pu"
  | "montant_pp_annualise"
  | "montant_ps"
  | "ca_estime"
  // Nombre de documents validés, asc = les moins conformes d'abord.
  | "conformite";

export interface ParametresListerAffaires extends ParametresPagination, FiltresEquipe, Periode {
  recherche?: string;
  personne_id?: string;
  tri?: TriAffaires;
  ordre?: Ordre;
  /** Le filtre des tuiles du Contrôle conformité. */
  conformite?: "conformes" | "a_traiter";
}

/* Référentiels */

/** Identité et rôle groupe de l'utilisateur du jeton. */
export type Moi = {
  id: string;
  email: string;
  nom: string;
  prenom: string;
  role_global: "admin_groupe" | "responsable_reseau" | null;
  /** Téléphone du CGP, ligne de signature des mails de RDV. Optionnel : le
   *  back l'ajoute en
   *  parallèle, un serveur pas encore à jour ne le sert pas ; la
   *  signature omet alors la ligne. */
  telephone?: string | null;
  /** Photo du conseiller pour l'avatar de l'en-tête.
   *  URL absolue et publique, servie par la route des images de signature :
   *  c'est la photo de sa signature de mail, pas un second
   *  dépôt. Optionnelle et nullable : absente d'un back pas encore à
   *  jour, nulle quand aucune photo n'est déposée. Les deux cas se
   *  traitent pareil, l'en-tête retombe sur les initiales. */
  photo_url?: string | null;
  /** L'utilisateur ne voit que SON
   *  portefeuille. La barre de filtres d'équipe ne lui sert à rien :
   *  filtrer sur un confrère ne rendrait que des zéros. Optionnel : absent
   *  d'un back pas encore à jour, il vaut faux. */
  borne_au_portefeuille?: boolean;
  /** Le serveur accepte les écritures
   *  du dossier client (personnes, rendez-vous, documents).
   *  Faux pour un responsable conformité sans autre rôle : il consulte, mène
   *  le contrôle LCB-FT et statue sur un gel, il ne réécrit pas ce qu'il
   *  contrôle. Optionnel : absent d'un back pas encore à jour, rien n'est
   *  masqué. */
  ecrit_les_dossiers?: boolean;
  /** Rattaché comme conseiller ou
   *  titulaire, donc porteur d'un portefeuille. Faux pour une assistante ou un
   *  responsable conformité : leur tableau de bord est celui du cabinet.
   *  Optionnel : absent d'un back pas encore à jour, rien ne change. */
  porte_un_portefeuille?: boolean;
  /** Une clé Mistral est utilisable (posée dans Réglages, ou repli sur
   *  `MISTRAL_API_KEY` du serveur). Faux : les gestes d'IA se disent
   *  désactivés et renvoient vers Réglages. Optionnel : absent d'un back
   *  pas encore à jour, l'IA est supposée disponible et le 409
   *  `mistral_non_configure` du geste fait foi. */
  ia_disponible?: boolean;
  /** Le lecteur peut poser, tester ou retirer la clé Mistral (administrateur
   *  ou titulaire d'un cabinet). Optionnel : absent, la carte de la clé se
   *  montre et le serveur tranche (403). */
  peut_regler_ia?: boolean;
};

export function moi(): Promise<Moi> {
  return requete<Moi>(`/moi`);
}

export function referentielConseillers(): Promise<ListeElements<ReferentielConseiller>> {
  return requete<ListeElements<ReferentielConseiller>>(`/referentiel/conseillers`);
}

export function referentielCabinets(): Promise<ListeElements<ReferentielCabinet>> {
  return requete<ListeElements<ReferentielCabinet>>(`/referentiel/cabinets`);
}

export function referentielReseaux(): Promise<ListeElements<ReferentielReseau>> {
  return requete<ListeElements<ReferentielReseau>>(`/referentiel/reseaux`);
}

/* Réassignation du conseiller d'une personne (tout statut) */

export function reassignerConseiller(
  personneId: string,
  conseillerId: string | null,
): Promise<ReassignationConseillerReponse> {
  return requete<ReassignationConseillerReponse>(
    `/personnes/${personneId}/conseiller`,
    { method: "PATCH", body: JSON.stringify({ conseiller_id: conseillerId }) },
  );
}

/* Bilan patrimonial */

/** `propre` : la ligne de CETTE personne, sans composition avec le bilan du
    *  foyer. C'est par là qu'on relit le bilan qu'un foyer n'a pas
 *  retenu : il n'est jamais supprimé, seulement plus servi par défaut. */
export function lireFichePatrimoniale(
  personneId: string,
  options: { propre?: boolean } = {},
): Promise<FichePatrimoniale> {
  const suffixe = options.propre ? "?propre=true" : "";
  return requete<FichePatrimoniale>(
    `/personnes/${personneId}/fiche-patrimoniale${suffixe}`,
  );
}

/** La version du document LU, renvoyée telle quelle à l'écriture (verrou
 *  optimiste). Les deux champs viennent du GET, aucun
 *  n'est une instruction : le serveur compare et refuse en 409
 *  `fiche_perimee` si ce n'est plus ce qu'il sert. Sans eux, un écran
 *  périmé n'écrase pas des champs, il écrase le bilan d'un foyer. */
export interface VersionFichePatrimoniale {
  updated_at: string | null;
  bilan_personne_id: string | null;
}

export function versionDeLaFiche(
  reponse: Pick<FichePatrimoniale, "updated_at" | "bilan_personne_id">,
): VersionFichePatrimoniale {
  // Nuls explicites, jamais absents : `JSON.stringify` supprime une clé
  // indéfinie, le serveur ne verrait plus la version du tout et refuserait
  // le corps (422). Un nul est une version, l'absence n'en est pas une.
  return {
    updated_at: reponse.updated_at ?? null,
    bilan_personne_id: reponse.bilan_personne_id ?? null,
  };
}

/** Les champs de la SOCIÉTÉ, et non de qui la détient : relus à la source sur
 *  une ligne rattachée, et écrits à la source depuis elle. Même liste que
 *  `bilan_foyer.CLES_SOCIETE_RELUES`. */
export const CLES_SOCIETE_A_LA_SOURCE = [
  "forme", "activite", "nature", "valorisation", "siret",
  "siegeAdresse", "siegeCodePostal", "siegeCommune",
  "dateCreation", "dateCloture", "banquePrincipale", "exercices",
  "holdingRevenusCommerciaux", "holdingRevenusDividendes", "holdingPartCommerciale",
] as const;

/** Écrit à la source les champs d'une société rattachée.
 *  `exercices` : les seules cases modifiées, par rang. `keepalive` : l'envoi
 *  de sortie, quand l'onglet se ferme. */
export function ecrireAuditSociete(
  societeId: string,
  champs: Record<string, unknown>,
  options: { keepalive?: boolean } = {},
): Promise<{ dirigeant_id: string; champs: Record<string, unknown> }> {
  return requete(`/personnes/${societeId}/audit-societe`, {
    method: "PATCH",
    body: JSON.stringify({ champs }),
    keepalive: options.keepalive ?? false,
  });
}

export function enregistrerFichePatrimoniale(
  personneId: string,
  donnees: Record<string, unknown>,
  options: {
    version: VersionFichePatrimoniale;
    keepalive?: boolean;
    /** D'OÙ VIENT L'ÉCRITURE. Faux quand
     *  l'écran qui enregistre ne montre pas l'identité de la personne : la
     *  fiche société écrit le document du dirigeant pour ses exercices, et
     *  les miroirs d'identité y réappliqueraient un `personne1` lu dix
     *  minutes plus tôt, donc annuleraient une correction faite ailleurs.
     *  Absent = vrai, le comportement de tous les autres écrans. */
    miroirsIdentite?: boolean;
  },
): Promise<FichePatrimoniale> {
  // `keepalive` : réservé à l'envoi de sortie de la fiche (autosave) :
  // le navigateur laisse la requête aboutir même si la page se décharge.
  // Plafond navigateur ~64 Ko sur les requêtes keepalive : en dessous du
  // plafond serveur de la fiche (500 Ko), l'envoi de sortie reste
  // un meilleur effort, le débounce a déjà réduit la fenêtre.
  return requete<FichePatrimoniale>(`/personnes/${personneId}/fiche-patrimoniale`, {
    method: "PUT",
    body: JSON.stringify({
      donnees,
      ...options.version,
      ...(options.miroirsIdentite === false ? { miroirs_identite: false } : {}),
    }),
    keepalive: options.keepalive ?? false,
  });
}

/** L'état civil d'UN membre du foyer, écrit sur SA ligne seule.
 *  `updatedAt` : la version de `?propre=true` de ce membre
 *  (nulle : sa ligne n'a jamais été écrite). 409 `fiche_perimee` si elle
 *  a changé depuis. La réponse porte la nouvelle version, nulle si rien
 *  n'a été écrit. */
export function ecrireEtatCivilMembre(
  personneId: string,
  personne1: Record<string, unknown>,
  updatedAt: string | null,
  options: { keepalive?: boolean } = {},
): Promise<{ personne1: Record<string, unknown>; updated_at: string | null }> {
  return requete(`/personnes/${personneId}/fiche-patrimoniale/etat-civil`, {
    method: "PUT",
    body: JSON.stringify({ personne1, updated_at: updatedAt }),
    keepalive: options.keepalive ?? false,
  });
}

/* Recherche globale (Cmd+K) */

export function rechercherCrm(q: string): Promise<ListeElements<ElementRecherche>> {
  return requete<ListeElements<ElementRecherche>>(`/crm/recherche${construireQueryString({ q })}`);
}

export type SuggestionAdresse = { libelle: string; adresse: string; code_postal: string; ville: string };

/** Suggestions d'adresse, par le serveur (la politique de sécurité du navigateur n'autorise pas un tiers). */
export function suggestionsAdresse(q: string): Promise<ListeElements<SuggestionAdresse>> {
  return requete<ListeElements<SuggestionAdresse>>(`/adresses/suggestions?q=${encodeURIComponent(q)}`);
}

/* Analyse IA des rendez-vous. POST synchrone, 30 à 60 s : le serveur
   transcrit et analyse dans la requête, pas de polling. */

export function analyserTranscriptRendezVous(
  personneId: string,
  rdvId: string,
  transcript: string,
): Promise<AnalyseRendezVousReponse> {
  return requete<AnalyseRendezVousReponse>(
    `/personnes/${personneId}/rendez-vous/${rdvId}/analyse-transcript`,
    { method: "POST", body: JSON.stringify({ transcript }) },
  );
}

/** Multipart champ « fichier » : `requete` laisse le navigateur poser
 *  lui-même le Content-Type (boundary comprise), jamais à la main. */
export function analyserAudioRendezVous(
  personneId: string,
  rdvId: string,
  fichier: File,
): Promise<AnalyseRendezVousReponse> {
  const corps = new FormData();
  corps.append("fichier", fichier);
  return requete<AnalyseRendezVousReponse>(
    `/personnes/${personneId}/rendez-vous/${rdvId}/analyse-audio`,
    { method: "POST", body: corps },
  );
}

/** Transcript en PDF (export Teams, Zoom, Tactiq...) : le serveur extrait
 *  la couche texte en local puis suit la même chaîne. */
export function analyserTranscriptPdfRendezVous(
  personneId: string,
  rdvId: string,
  fichier: File,
): Promise<AnalyseRendezVousReponse> {
  const corps = new FormData();
  corps.append("fichier", fichier);
  return requete<AnalyseRendezVousReponse>(
    `/personnes/${personneId}/rendez-vous/${rdvId}/analyse-transcript-pdf`,
    { method: "POST", body: corps },
  );
}

export function listerPropositionsTranscript(
  personneId: string,
): Promise<ListeElements<PropositionTranscript>> {
  return requete<ListeElements<PropositionTranscript>>(
    `/personnes/${personneId}/propositions-transcript`,
  );
}

/** Les champs extraits des pièces déposées, les plus récents d'abord. Sert
 *  la carte du plafond d'épargne retraite. */
export function listerPropositionsExtraction(
  personneId: string,
): Promise<ListeElements<PropositionExtraction>> {
  return requete<ListeElements<PropositionExtraction>>(
    `/personnes/${personneId}/propositions-extraction`,
  );
}

export function agirSurPropositionTranscript(
  id: string,
  action: ActionPropositionTranscript,
): Promise<void> {
  return requete<void>(`/propositions-transcript/${id}`, {
    method: "POST",
    body: JSON.stringify({ action }),
  });
}
