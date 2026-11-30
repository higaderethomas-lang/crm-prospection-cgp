/**
 * Types alignés lettre à lettre sur le contrat d'API du back.
 * Toute forme (enum, libellé, corps de requête, réponse) reprend celle que
 * le serveur sert, pas une supposition.
 */
import { NOM_RAPPORT_PAR_DEFAUT } from "@/lib/nom-rapport";
import { libelleQuestionnaireSigne } from "@/lib/libelles-questionnaires";

/* Énumérations (valeurs API exactes) */

export type StatutLead =
  | "nouveau"
  | "injoignable"
  | "a_rappeler"
  | "rdv_pris"
  | "pas_interesse"
  | "hors_cible"
  | "opposition";

/** Résultat d'un appel du journal. */
export type ResultatAppel =
  | "rdv"
  | "a_relancer"
  | "pas_interesse"
  | "hors_cible"
  | "opposition"
  | "pas_de_reponse"
  | "messagerie"
  | "faux_numero";

export type ProfilLead = "dirigeant" | "salarie";

export type OriginePersonne =
  | "cold_call"
  | "reseau_personnel"
  | "recommandation"
  | "apporteur"
  | "linkedin"
  | "evenement"
  | "autre";

export type EtapeOpportunite = "r_moins_1" | "r0" | "r1" | "r2" | "r_sign";

// Écrit par la signature, la perte et la pause, exposé sur la ligne
// prospect (`statut_opportunite`). `signee` : le dossier est sorti du pipe
// après Rsign, gagné ; il reste dans la liste Prospects, filtre « Signés ».
export type StatutOpportunite = "en_cours" | "signee" | "perdue" | "en_pause";

/** Le domaine d'un business potentiel : ce qu'on vend, pas comment le client
 *  paie (les quatre montants valent pour tous les domaines). */
export type Domaine =
  | "epargne"
  | "retraite"
  | "prevoyance"
  | "sante"
  | "emprunteur"
  | "immobilier";

// Dérivé de l'étape ; cycle de vie (statut_rendez_vous) différé.
export type TypeRendezVous =
  | "presentation"
  | "bilan_patrimonial"
  | "strategie"
  | "allocation"
  | "signature"
  // Hors pipe : posés depuis la fiche, jamais par une action du pipe.
  | "appel"
  | "autre";

export type TypeRendezVousHorsPipe = Extract<TypeRendezVous, "appel" | "autre">;

// Valeurs vues dans les exemples du contrat ; pas listée comme enum
// Postgres, donc pas de garantie d'exhaustivité au-delà de ces deux.
export type Civilite = "M." | "Mme";

/* Libellés d'affichage (API -> front) */

export const LIBELLES_STATUT_LEAD: Record<StatutLead, string> = {
  nouveau: "Nouveau",
  injoignable: "Injoignable",
  a_rappeler: "À relancer",
  rdv_pris: "RDV pris",
  pas_interesse: "Pas intéressé",
  hors_cible: "Hors cible",
  opposition: "Opposition",
};

export const LIBELLES_ORIGINE: Record<OriginePersonne, string> = {
  cold_call: "Cold call",
  reseau_personnel: "Réseau personnel",
  recommandation: "Recommandation",
  apporteur: "Apporteur",
  linkedin: "LinkedIn",
  evenement: "Événement",
  autre: "Autre",
};

export const LIBELLES_ETAPE: Record<EtapeOpportunite, string> = {
  r_moins_1: "R-1 · Présentation du cabinet",
  r0: "R0 · Entrée en relation",
  r1: "R1 · Découverte et bilan",
  r2: "R2 · Préconisation",
  r_sign: "Rsign · Signature",
};

export const LIBELLES_DOMAINE: Record<Domaine, string> = {
  epargne: "Épargne",
  retraite: "Retraite",
  prevoyance: "Prévoyance",
  sante: "Santé",
  emprunteur: "Emprunteur",
  immobilier: "Immobilier",
};





/* Ordres métier (tri funnel / pipe) */

export const ETAPES_ORDRE: EtapeOpportunite[] = ["r_moins_1", "r0", "r1", "r2", "r_sign"];

/**
 * Les étapes qu'on CHOISIT pour un prospect,
 * R0 puis R1 puis R2. Le statut (lead, prospect, client) et l'étape sont deux
 * informations distinctes : R-1 (la présentation du cabinet) est le temps du
 * lead, il ne se choisit plus ; Rsign ne se choisit pas non plus, on y
 * arrive par l'avancement depuis R2. `ETAPES_ORDRE` garde les cinq : des
 * opportunités déjà en R-1 existent et se lisent toujours.
 */
export const ETAPES_PROSPECT: EtapeOpportunite[] = ["r0", "r1", "r2"];


/* Format d'erreur unique */

export interface ApiErreurCorps {
  erreur: {
    code: string;
    message: string;
    details?: Record<string, string>;
  };
}

/* Pagination, tri, recherche, filtres d'équipe */

export interface ReponsePaginee<T> {
  elements: T[];
  total: number;
  page: number;
  par_page: number;
}

// Réponse non paginée à un seul niveau ("elements" sans total/page/par_page),
// utilisée par les endpoints explicitement non paginés du contrat
// (interactions, historique des potentiels, événements, référentiels).
export interface ListeElements<T> {
  elements: T[];
}

export type Ordre = "asc" | "desc";

export interface ParametresPagination {
  page?: number;
  par_page?: number;
}

// Barre Responsable / Cabinet / Conseiller, cumulable sur toutes les
// listes, le kanban et les stats.
export interface FiltresEquipe {
  conseiller_id?: string;
  cabinet_id?: string;
  reseau_id?: string;
}

/* GET /leads */

export interface Lead {
  id: string;
  civilite: Civilite | null;
  nom: string;
  prenom: string | null;
  /** « morale » pour un lead société. La liste le
   *  nomme dans la colonne Société, pas Dirigeant. */
  nature?: string;
  /** Anniversaires clients (YYYY-MM-DD). */
  date_naissance: string | null;
  telephone: string | null;
  email: string | null;
  origine: OriginePersonne | null;
  statut_lead: StatutLead;
  archive: boolean;
  conseiller_id: string | null;
  conseiller_nom: string | null;
  titre_poste: string | null;
  entreprise: string | null;
  linkedin_url: string | null;
  photo_url: string | null;
  import_lot_id: string | null;
  date_relance: string | null;
  statut_lead_depuis: string | null;
  // Fiche entreprise et RGPD du lead.
  profil_lead?: ProfilLead | null;
  entreprise_ville?: string | null;
  entreprise_forme?: string | null;
  entreprise_siren?: string | null;
  entreprise_naf?: string | null;
  entreprise_effectif?: string | null;
  entreprise_activite?: string | null;
  entreprise_ca?: number | null;
  entreprise_resultat?: number | null;
  base_legale?: string | null;
  date_collecte?: string | null;
  date_purge?: string | null;
  /** Le reste de la fiche du lead. La société commerciale (`societe_op_*`) quand elle
   *  diffère de la holding ; son effectif et son activité restent
   *  `entreprise_effectif` / `entreprise_activite`. */
  annee_naissance?: number | null;
  entreprise_exercice?: string | null;
  entreprise_region?: string | null;
  entreprise_autres?: string | null;
  societe_op_nom?: string | null;
  societe_op_siren?: string | null;
  societe_op_ca?: number | null;
  commentaire_import?: string | null;
  source_donnees?: string | null;
  /** « Pris le » : heure du dernier appel conclu en RDV. */
  rdv_pris_le?: string | null;
  /** Gestion des leads : information RGPD donnée, et le
   *  « Dernier conseiller » d'un lead passé au pot commun. */
  info_donnee_le?: string | null;
  conseiller_precedent_id?: string | null;
  conseiller_precedent_nom?: string | null;
  /** Le dernier appel du journal, nul si jamais appelé. */
  dernier_appel?: DernierAppel | null;
  /** Jour du rappel possible d'un « pas intéressé » (YYYY-MM-DD), sinon nul. */
  bloque_jusqu_au?: string | null;
  opposition?: boolean;
  created_at: string;
  updated_at: string;
  /** Le lecteur peut-il écrire CE lead ? Lu avant
   *  `/moi` par `useEcritureDossier`. */
  peut_ecrire?: boolean;
}

interface DernierAppel {
  resultat: ResultatAppel;
  appele_le: string;
  auteur_nom: string | null;
  commentaire: string | null;
  date_prevue: string | null;
}

/* Journal d'appels d'un lead */

export interface AppelLead {
  id: string;
  resultat: ResultatAppel;
  decroche: boolean;
  appele_le: string;
  date_prevue: string | null;
  commentaire: string | null;
  auteur_id: string | null;
  auteur_nom: string | null;
}

export interface EnregistrerAppelCorps {
  resultat: ResultatAppel;
  /** ISO 8601 avec fuseau. */
  date_prevue?: string;
  commentaire?: string;
  /** « Origine du contact et droit d'opposition indiqués » (RGPD). */
  info_donnee?: boolean;
}

/* GET /crm/stats/prospection */

export interface StatsProspection {
  leads: number;
  appeles: number;
  decroches: number;
  taux_decroche_pct: number;
  rdv_pris: number;
  taux_rdv_pct: number;
  nb_actifs: number;
  nb_archives: number;
}

/* POST /leads */

export interface CreerLeadCorps {
  nom: string;
  prenom?: string;
  telephone?: string;
  email?: string;
  origine?: OriginePersonne;
  conseiller_id?: string;
  cabinet_id?: string;
}

/* PATCH /leads/{id} */

export interface PatchLeadCorps {
  // Correction des noms pollués par les imports
  // LinkedIn. `nom` ne s'efface pas (422 serveur), `prenom` si.
  nom?: string;
  prenom?: string | null;
  // Email et téléphone éditables.
  telephone?: string | null;
  email?: string | null;
  statut_lead?: StatutLead;
  titre_poste?: string | null;
  entreprise?: string | null;
  linkedin_url?: string | null;
  conseiller_id?: string | null;
  archive?: boolean;
  date_relance?: string | null;
  // Nullable, effacement par null explicite.
  date_naissance?: string | null;
  // Fiche entreprise et RGPD.
  profil_lead?: ProfilLead | null;
  entreprise_ville?: string | null;
  entreprise_forme?: string | null;
  entreprise_siren?: string | null;
  entreprise_naf?: string | null;
  entreprise_effectif?: string | null;
  entreprise_activite?: string | null;
  entreprise_ca?: number | null;
  entreprise_resultat?: number | null;
  entreprise_exercice?: string | null;
  entreprise_region?: string | null;
  entreprise_autres?: string | null;
}

/* Interactions */

export interface Interaction {
  id: string;
  date: string;
  texte: string;
  auteur_id: string;
  auteur_nom: string;
}

export interface CreerInteractionCorps {
  texte: string;
}

/* POST /leads/import */

export interface ImporterLeadsLigne {
  nom: string;
  prenom?: string;
  // Facultatif : un export de prospection par mail n'a
  // pas de numéro. Le serveur exige un moyen de JOINDRE, téléphone OU email.
  telephone?: string;
  email?: string;
  titre_poste?: string;
  entreprise?: string;
  linkedin_url?: string;
  // URL source (LinkedIn, signée, expire) : le serveur télécharge une copie
  // et ne conserve jamais cette valeur telle quelle.
  photo_url?: string;
  /** Colonne optionnelle de l'import (YYYY-MM-DD). */
  date_naissance?: string;
  /** La civilité du fichier, « M. » ou « Mme ». */
  civilite?: "M." | "Mme";
  /** Le fichier de prospection : holding, société
   *  commerciale, commentaire et RGPD. */
  annee_naissance?: number;
  entreprise_siren?: string;
  entreprise_forme?: string;
  entreprise_ca?: number;
  entreprise_resultat?: number;
  entreprise_exercice?: string;
  entreprise_naf?: string;
  entreprise_ville?: string;
  entreprise_region?: string;
  societe_op_nom?: string;
  societe_op_siren?: string;
  societe_op_ca?: number;
  entreprise_effectif?: string;
  entreprise_activite?: string;
  entreprise_autres?: string;
  commentaire_import?: string;
  source_donnees?: string;
  base_legale?: string;
  date_collecte?: string;
  date_purge?: string;
  /** Les colonnes du fichier qu'aucun champ ne reçoit, « Colonne : valeur »
   *  par ligne : un commentaire de la fiche. */
  informations_supplementaires?: string;
}

export interface ImporterLeadsCorps {
  origine: OriginePersonne;
  cabinet_id?: string;
  // Un conseiller pour tout le lot. OBLIGATOIRE : un lot sans conseiller
  // laisse ses personnes invisibles de tous les briefings.
  conseiller_id: string;
  lignes: ImporterLeadsLigne[];
}

export interface ImporterLeadsReponse {
  import_lot_id: string;
  nb_importes: number;
  /** Les leads créés, dans l'ordre des lignes CRÉÉES (les doublons
   *  écartés n'y sont pas, `doublons` donne leurs rangs) : c'est ce qui
   *  permet d'enrichir les seules lignes cochées à l'aperçu. */
  lead_ids?: string[];
  /** Lignes entrées sans leur adresse, qui ne pouvait pas être
   *  routée. */
  nb_emails_ignores?: number;
  /** Lignes non créées, doublons du fichier ou d'une
   *  fiche du périmètre. */
  doublons?: DoublonLigne[];
}

/* Doublons de personnes */

export interface LigneDoublon {
  nom?: string | null;
  prenom?: string | null;
  telephone?: string | null;
  email?: string | null;
  /** ISO `YYYY-MM-DD`. Deux homonymes nés à des dates
   *  différentes ne sont pas un doublon, à l'aperçu comme à l'import. */
  date_naissance?: string | null;
}

export type CritereDoublon = "email" | "telephone" | "nom";

export interface CorrespondanceDoublon {
  personne_id: string;
  nom: string;
  prenom: string | null;
  statut: "lead" | "prospect" | "client";
  archive: boolean;
  conseiller_nom: string | null;
  criteres: CritereDoublon[];
}

export interface DoublonLigne {
  /** Index dans la liste envoyée (base 0). */
  rang: number;
  /** La ligne précédente de la même liste qu'elle répète. */
  doublon_de_rang: number | null;
  criteres_internes: CritereDoublon[];
  correspondances: CorrespondanceDoublon[];
}

export interface ReponseDoublons {
  doublons: DoublonLigne[];
}

/* GET /prospects (et forme partagée par le kanban, la promotion, le
   changement d'étape et la création) */

export interface PotentielAgrege {
  montant_pu: number;
  montant_pp_annualise: number;
  montant_ps: number;
  prime_annuelle_ht: number;
}

/** Profil servi sur la liste des prospects : les objectifs du bilan. */
interface ProfilClient {
  objectifs: string[];
}

export interface Prospect {
  id: string;
  /** « physique » ou « morale ». Une morale est une
   *  SOCIÉTÉ - l'écran dit « Société » à la place d'un prénom absent, et
   *  marque la ligne d'un symbole d'entreprise. */
  nature?: string;
  /** Le statut de la PERSONNE : un client signé
   *  revenu dans le pipe est servi par le kanban avec `statut: "client"`, et
   *  sa carte doit ouvrir sa fiche CLIENT. Optionnel côté type : un back pas
   *  encore à jour ne le sert pas, et « prospect » reste le repli. */
  statut?: "prospect" | "client";
  civilite: Civilite | null;
  nom: string;
  prenom: string | null;
  telephone: string | null;
  email: string | null;
  conseiller_id: string | null;
  conseiller_nom: string | null;
  // null quand la personne n'a plus d'opportunité en_cours (prospect
  // perdu) : la liste couvre tous les prospects, le kanban non.
  etape: EtapeOpportunite | null;
  date_prochain_rdv: string | null;
  // Heure optionnelle du prochain rendez-vous, "HH:MM:SS".
  heure_prochain_rdv: string | null;
  /** Le business potentiel agrégé de la personne (PU, PP, PS saisis à la
   *  main) : la carte du kanban en tire sa pastille de taille. */
  potentiel: PotentielAgrege;
  opportunite_id: string | null;
  // L'état de pipe se lit, il ne se déduit plus de
  // `etape === null`. null = la personne n'a jamais eu d'opportunité (conjoint
  // créé depuis un foyer) : hors pipe, mais surtout PAS perdue.
  statut_opportunite: StatutOpportunite | null;
  profil: ProfilClient;
  photo_url: string | null;
  // Dernier RDV non honoré sans remplaçant planifié (badge
  // "RDV manqué" de la carte kanban, retombe à la replanification).
  rdv_manque: boolean;
  // La perte de la ligne perdue. Nuls sur les
  // lignes du pipe et sur les pertes antérieures aux champs.
  issue_perte: IssuePerte | null;
  commentaire_perte: string | null;
  // La date à laquelle on reprend le prospect mis en
  // pause. Nulle partout ailleurs.
  date_relance: string | null;
  // L'opportunité en cours porte au moins un passage forcé
  // (dérogation de conformité). Marqueur discret de la carte kanban : la
  // traçabilité doit se voir. Ne retombe jamais.
  derogation_conformite: boolean;
  /** Le lecteur peut-il écrire CE dossier ? */
  peut_ecrire?: boolean;
  /** Les membres du foyer, dans l'ordre du foyer, pour
   *  nommer la ligne comme la fiche (`nomDeLigne`). Vide pour une personne
   *  seule ou quand la fiche ne se titre pas au foyer. */
  membres_foyer?: { prenom: string | null; nom: string }[];
  created_at: string;
  updated_at: string;
}

/* GET /crm/kanban */

export interface KanbanColonne {
  etape: EtapeOpportunite;
  cartes: Prospect[];
  totaux: PotentielAgrege;
}

export interface KanbanTotaux extends PotentielAgrege {
  /** Les PERSONNES dont le business est chiffré, pas des contrats. */
  nb_contrats: number;
  nb_prospects: number;
}

export interface KanbanReponse {
  etapes: KanbanColonne[];
  totaux: KanbanTotaux;
}

/* POST /leads/{id}/promotion */

export interface PromouvoirLeadCorps {
  date_rdv: string;
  /* Heure optionnelle du rendez-vous, "HH:MM". Nullable et requise,
     comme `commentaire` de ChangerEtapeCorps : l'appelant décide
     explicitement, il n'oublie pas la clé. */
  heure_rdv: string | null;
  etape: EtapeOpportunite;
}

/* PATCH /prospects/{id}/etape */

/* Le passage d'étape ne fait plus que le rendez-vous :
   `potentiel_confirme` et `forcer_conformite` ont disparu avec les gardes
   serveur qu'ils servaient. */
export interface ChangerEtapeCorps {
  etape_cible: EtapeOpportunite;
  date_rdv: string;
  heure_rdv: string | null;
  /* Avancée : compte rendu du rendez-vous quitté. Recul : motif du recul.
     Facultatif côté API (absence = null) ; requis ici pour forcer
     l'appelant à décider explicitement plutôt que d'oublier la clé. */
  commentaire: string | null;
  /* L'ANTI-DOUBLE : le conseiller vient
     d'envoyer SON mail depuis la modale, la confirmation automatique n'est
     pas programmée. Le rappel de veille, lui, part toujours.

     C'est le front qui l'annonce parce qu'il est le seul à le savoir : le
     mail manuel part AVANT le changement d'étape, quand le rendez-vous
     cible n'existe pas encore côté serveur. */
  confirmation_manuelle_envoyee?: boolean;
}

/* POST /prospects */

export interface CreerProspectCorps {
  civilite?: Civilite;
  prenom: string;
  nom: string;
  email?: string;
  telephone?: string;
  ville?: string;
  code_postal?: string;
  profession?: string;
  origine?: OriginePersonne;
  conseiller_id?: string;
  cabinet_id?: string;
  date_rdv?: string;
  // Étape d'entrée dans le pipe : défaut serveur `r_moins_1`,
  // comme le comportement qu'imposait l'endpoint jusque-là.
  etape?: EtapeOpportunite;
  notes_objectifs?: string;
}

/* Potentiels business : saisis à la main, sans gamme ni allocation */

export interface PotentielLigne {
  id: string;
  domaine: Domaine;
  assureur_pressenti: string | null;
  produit_pressenti: string | null;
  montant_pu: number;
  montant_pp_annualise: number;
  montant_ps: number;
  prime_annuelle_ht: number;
  commentaire: string | null;
  created_at: string;
  updated_at: string;
}

export interface PotentielsReponse {
  elements: PotentielLigne[];
  totaux: PotentielAgrege;
  /** Étape de l'opportunité en cours, nulle hors pipe. */
  etape_en_cours: EtapeOpportunite | null;
  /** L'état de pipe de la personne ; nul = jamais entrée. */
  statut_opportunite: StatutOpportunite | null;
  statut_personne: "lead" | "prospect" | "client" | null;
  conseiller_id?: string | null;
  conseiller_nom?: string | null;
  objectifs_bilan?: string[];
}

export interface CreerPotentielLigneCorps {
  domaine: Domaine;
  assureur_pressenti?: string | null;
  produit_pressenti?: string | null;
  montant_pu?: number;
  montant_pp_annualise?: number;
  montant_ps?: number;
  prime_annuelle_ht?: number;
  commentaire?: string | null;
}

export interface CreerPotentielsCorps {
  lignes: CreerPotentielLigneCorps[];
}

/** Édition en place, mêmes champs que la création, tous facultatifs. */
export type PatchPotentielCorps = Partial<CreerPotentielLigneCorps>;

/** Un cas du mémo LCB-FT lu dans le dossier, qui fait sortir le contrôle. */
export interface MotifLcbft {
  motif: string;
  libelle: string;
}

/* POST /prospects/{id}/signature : le dossier en Rsign est marqué signé
   (gagné) et sort du pipe, sans créer de client ni d'affaire. */

export interface SignerProspectCorps {
  /** AAAA-MM-JJ, jamais dans le futur. */
  date_signature: string;
  commentaire: string | null;
}

/* PATCH /prospects/{id}/perte */

// Taxonomie des pertes. hors_cible : étapes R-1 et R0 seulement
// (409 motif_invalide au-delà).
export type MotifPerte = "pas_interesse" | "hors_cible" | "autre";

export const LIBELLES_MOTIF_PERTE: Record<MotifPerte, string> = {
  pas_interesse: "Pas intéressé",
  hors_cible: "Hors cible",
  autre: "Autre",
};

// La perte se qualifie, définitive ou simple
// report.
export type IssuePerte = "definitive" | "report";

export const LIBELLES_ISSUE_PERTE: Record<IssuePerte, string> = {
  definitive: "Perte définitive",
  report: "Report",
};

export interface PerdreProspectCorps {
  motif: MotifPerte;
  // Requis tous deux : l'issue fermée et le commentaire
  // libre (non vide après rognage, 2000 caractères au plus, 422 sinon).
  issue: IssuePerte;
  commentaire: string;
}

/* PATCH /prospects/{id}/pause */

export interface MettreEnPauseCorps {
  // Requise : on force une date de relance. Jamais passée (409 date_passee).
  date_relance: string;
}

/* POST /prospects/{id}/rdv/no-show */

// Taxonomie interne du rendez-vous manqué, à faire valider par le métier.
export type MotifNonHonore =
  | "sans_nouvelle"
  | "prevenu_dernier_moment"
  | "report_demande"
  | "autre";

export const LIBELLES_MOTIF_NON_HONORE: Record<MotifNonHonore, string> = {
  sans_nouvelle: "Sans nouvelle",
  prevenu_dernier_moment: "Prévenu au dernier moment",
  report_demande: "Report demandé",
  autre: "Autre",
};

export interface NoShowCorps {
  motif: MotifNonHonore;
}

/* Écran Clients */

/* Écran Affaires */

/* Création d'affaire (via signature) */

/* Événements d'affaire */

/* Référentiels */

export interface ReferentielConseiller {
  id: string;
  nom: string;
  prenom: string;
  // Cabinets visibles auxquels le conseiller est rattaché : sert la cascade
  // réseau -> cabinet -> conseiller de la barre de filtres (extension contrat).
  cabinet_ids: string[];
}

export interface ReferentielCabinet {
  id: string;
  nom: string;
  reseau_id: string;
  /** Ce que l'utilisateur y écrit : `cabinet` (entier),
   *  `portefeuille` (pour lui ou sans conseiller), `null` (rien). Absent :
   *  back plus ancien, le serveur tranche. */
  ecriture?: "cabinet" | "portefeuille" | null;
}

export interface ReferentielReseau {
  id: string;
  nom: string;
}

/* Analytics CRM : séries et agrégats */

export interface Periode {
  date_debut?: string;
  date_fin?: string;
}

export type Granularite = "jour" | "semaine" | "mois" | "annee";

export interface BucketProspection {
  periode: string;
  leads: number;
  appeles: number;
  decroches: number;
  rdv_pris: number;
}

/* Bilan patrimonial */

export interface FichePatrimoniale {
  donnees: Record<string, unknown>;
  // Champs du CRM, jamais figés dans le JSON de la fiche : repli
  // d'affichage et pré-remplissage tant que le bilan a ses champs vides.
  personne: {
    /** La fiche société retrouve son dirigeant et son
     *  bloc de qualification par ces quatre-là. Optionnels côté type : les
     *  tests et `fusionnerFiche` construisent des résumés sans eux. */
    id?: string;
    nature?: string;
    statut?: string | null;
    dirigeant_id?: string | null;
    societe_origine_id?: string | null;
    /** Qui signe pour la morale déjà, servi pour que
     *  le sélecteur de signataire le sache après un rechargement - le
     *  dirigeant peut signer sans être bénéficiaire effectif. */
    signataire_id?: string | null;
    nom: string;
    prenom: string | null;
    telephone: string | null;
    email: string | null;
    /** La ligne de voie. Optionnelle côté type : un
     *  back pas encore à jour ne la sert pas. */
    adresse?: string | null;
    ville: string | null;
    code_postal: string | null;
    profession: string | null;
    /** L'entreprise du lead : pré-remplit `personne1.employeur` du bilan
     *  Optionnelle côté type, comme
     *  l'adresse. */
    entreprise?: string | null;
    /** Le titre du poste du lead : pré-remplit `personne1.profession` à
     *  défaut de profession. Optionnel. */
    titre_poste?: string | null;
    notes_objectifs: string | null;
    /** Pré-remplit personne1.dateNaissance du bilan. */
    date_naissance: string | null;
    /** L'affectation courante, pour le sélecteur de
     *  conseiller de la fiche. Optionnel côté type : `fusionnerFiche` et
     *  ses tests construisent des résumés sans lui, seul le sélecteur le
     *  lit (`?? null`). */
    conseiller_id?: string | null;
    /** Pré-remplit `personne1.civilite` du bilan tant
     *  qu'elle est vide. C'est elle qui permet à l'attribution d'afficher
     *  les PRÉNOMS des deux membres au lieu de « Monsieur » et « Madame ».
     *  Optionnelle : un back pas encore à jour ne la sert pas. */
    civilite?: string | null;
  };
  updated_at: string | null;
  /** Bilan commun au foyer. `bilan_personne_id` : le
   *  membre dont la ligne porte le volet commun de ce qui est servi ; il
   *  vaut la personne interrogée hors foyer, cas courant. */
  bilan_personne_id?: string | null;
  /** Le bilan affiché est celui d'un AUTRE membre : l'écran doit le dire,
   *  sinon le conseiller croit remplir deux bilans et n'en remplit qu'un. */
  bilan_partage?: boolean;
  /** Deux bilans remplis, aucun arbitrage rendu : l'écran doit demander. */
  choix_bilan_requis?: boolean;
  /** Cette personne porte un volet commun non vide sur SA propre ligne.
   *  Avec `bilan_partage`, c'est le bilan conservé que le foyer n'a pas
   *  retenu : jamais réécrit, relisible par `?propre=true`. */
  bilan_propre_rempli?: boolean;
  /** Les membres que le document NOMME, porteur du
   *  bilan en tête. L'ordre est celui du foyer et non celui de la fiche
   *  ouverte : c'est lui qui fait qu'une attribution désigne la même
   *  personne des deux côtés. Un seul élément = pas de foyer à deux,
   *  l'écran retombe sur les deux blocs d'état civil du bilan. Optionnel :
   *  un back pas encore à jour ne le sert pas. */
  membres_bilan?: {
    personne_id: string;
    prenom: string | null;
    nom: string;
    civilite: string | null;
    /** Le revenu annuel déclaré sur la ligne de CE membre : c'est de là que
     *  se somment les revenus du foyer, égaux des deux côtés. */
    revenu_annuel: string;
  }[];
  /** Les mêmes membres que `membres_bilan`, dans l'ordre FIXE du foyer
   *  (premier membre, puis ancienneté) : celui de l'affichage (titre,
   *  pastilles, schéma de détention). `membres_bilan` garde le porteur en
   *  tête et l'interprétation des positions héritées. Optionnel : un back
   *  d'avant ne le sert pas. */
  membres_foyer?: {
    personne_id: string;
    prenom: string | null;
    nom: string;
    civilite: string | null;
    revenu_annuel: string;
  }[];
  /** Le serveur accepterait les écritures du dossier de CETTE personne
   * : `useEcritureDossier` le préfère à
   *  `/moi`. Optionnel : absent, l'écran retombe sur la capacité de `/moi`. */
  peut_ecrire?: boolean;
}

/* PATCH /personnes/{id}/conseiller */

export interface ReassignationConseillerReponse {
  id: string;
  conseiller_id: string | null;
  conseiller_nom: string | null;
}

/* GET /personnes/{id}/rendez-vous */

export interface ElementRendezVous {
  id: string;
  type: TypeRendezVous;
  date_prevue: string;
  // Heure optionnelle, "HH:MM:SS".
  heure_prevue: string | null;
  /* `annule` : prévu, puis plus lieu d'être. Posé par la
     reprise d'un prospect en pause sur la relance qu'elle referme. */
  statut: "planifie" | "honore" | "reporte" | "non_honore" | "annule";
  // Posé quand statut = non_honore, null sinon.
  motif_non_honore: MotifNonHonore | null;
  /* Compte rendu du rendez-vous, null tant que personne n'en
     a écrit. */
  commentaire: string | null;
  /* Nom personnalisé, null tant que
     personne n'en a écrit : l'écran affiche alors le libellé du type. */
  titre: string | null;
  created_at: string;
}

export const LIBELLES_TYPE_RDV: Record<TypeRendezVous, string> = {
  presentation: "Présentation du cabinet",
  bilan_patrimonial: "Bilan patrimonial",
  strategie: "Stratégie d'investissement",
  allocation: "Préconisation",
  signature: "Signature",
  appel: "Appel",
  autre: "Autre rendez-vous",
};

export const LIBELLES_STATUT_RDV: Record<ElementRendezVous["statut"], string> = {
  planifie: "Planifié",
  honore: "Honoré",
  reporte: "Reporté",
  non_honore: "Manqué",
  annule: "Annulé",
};

/* GET /personnes/{id}/journal */

export type TypeEntreeJournal =
  | "interaction" | "rdv" | "changement_etape" | "derogation_conformite"
  | "signature" | "evenement_affaire" | "piece_deposee" | "verdict_piece"
  | "email_envoye" | "lien_depot" | "criblage";

export interface EntreeJournal {
  id: string;
  type: TypeEntreeJournal;
  date: string;
  libelle: string;
  auteur: string | null;
}

/* GET /personnes/{id}/journal/mails/{id} : le contenu réellement
   envoyé d'une ligne `email_envoye`. Ni date ni auteur : la ligne du
   journal les porte déjà. `corps` est du TEXTE, jamais du HTML. */

export interface DetailMailJournal {
  id: string;
  sujet: string;
  corps: string;
  destinataire: string;
}

/* GET /crm/analytics/prospection-par-origine */

/* GET /crm/analytics/conversion-etapes */

/* GET /crm/rendez-vous-a-venir */

/* GET /crm/recherche */

export interface ElementRecherche {
  id: string;
  nom: string;
  prenom: string | null;
  statut: "lead" | "prospect" | "client";
}

/* Conformité. Fichier partagé en ajout seul : les champs
   `Affaire.conformite` (unknown) et `AffairePersonne` restent tels quels,
   la lecture typée passe par `lib/conformite.ts`. */

// La liste des « Templates réglementaires » de l'Administration
// (AdminTemplates.tsx) est la source de vérité des documents réglementaires
// : les six documents
// obligatoires de la liste.
export type TypeDocumentConformite =
  | "entree_relation"
  | "rapport_conseil"
  | "connaissance_client"
  | "lettre_mission"
  | "rapport_lcb_ft"
  | "questionnaire_esg"
  /* Le type porte TOUT ce
     qui a existé : les documents déjà générés dans un type retiré de la
     liste restent lisibles, et l'écran doit savoir les nommer. Ce qu'une
     enveloppe RÉCLAME se dit ailleurs (`DOCUMENTS_CLIENT`,
     `DOCUMENTS_SOUSCRIPTION`). */
  | "bilan_patrimonial"
  | "lcb_ft_affaire";

/* CE QUE CHAQUE ENVELOPPE RÉCLAME. Deux
   listes explicites, plus une dérivation de l'énuméré : celui-ci porte
   aussi ce qui a été retiré, et une enveloppe qui le lirait réclamerait des
   documents que le métier ne demande plus.

   Retirés de la liste attendue, conservés en base : `lettre_mission`,
   `connaissance_client` (QCT) et `questionnaire_esg`, remplacés par les
   trois lignes de renvoi vers les questionnaires. */
export const DOCUMENTS_CLIENT: TypeDocumentConformite[] = [
  "entree_relation",
  "bilan_patrimonial",
  "rapport_lcb_ft",
];

/** TOUT ce que l'énuméré porte, retirés compris, dans l'ordre historique.
 *  Sert les cartes de LIBELLÉS et rien d'autre : un document généré
 *  avant le retrait de son type doit garder son nom à l'écran (le Drive le
 *  montre), même si plus aucune enveloppe ne le réclame. Le dériver des listes attendues
 *  aurait laissé ces documents anonymes. */
export const TOUS_TYPES_CONFORMITE: TypeDocumentConformite[] = [
  "entree_relation",
  "rapport_conseil",
  "connaissance_client",
  "lettre_mission",
  "rapport_lcb_ft",
  "questionnaire_esg",
  "bilan_patrimonial",
  "lcb_ft_affaire",
];

// Libellés de la liste des Templates réglementaires (AdminTemplates.tsx).
export const LIBELLES_DOCUMENT_CONFORMITE: Record<TypeDocumentConformite, string> = {
  entree_relation: "DER",
  /* LE NOM SUIT LE CABINET. Ce libellé est le nom SANS
     cabinet ; l'écran pose celui de `/moi` par-dessus
     (`libellesDocumentConformite`, `useNomRapport`). Le CODE de l'énuméré
     (`rapport_conseil` côté conformité, `rapport_adequation` côté
     réglementaire, legs historique) ne bouge pas. */
  rapport_conseil: NOM_RAPPORT_PAR_DEFAUT,
  /* LE NOM DE LEUR CARTE, PRÉFIXÉ : un seul nom pour la même chose,
     « Questionnaire : » suivi du nom de la carte. Le
     conseiller cochait « Questionnaire de connaissance client (QCT) » dans
     le wizard sans pouvoir le rapprocher de « Connaissance & expérience »,
     la carte où il venait de le remplir. Source unique :
     `lib/libelles-questionnaires.ts`, et son jumeau côté serveur
     (`app/services/signature_electronique.py`) porte le même texte. */
  connaissance_client: libelleQuestionnaireSigne("connaissance"),
  lettre_mission: "Lettre de mission",
  /* UN SEUL NOM PAR CONTRÔLE. Le même
     document se lisait « Contrôle LCB-FT client » sur la fiche, « Rapport
     LCB-FT » dans l'assistant d'enveloppe et « LCB-FT » ici. « LCB-FT »
     tout court valait dans l'enveloppe du
     client, dont l'en-tête porte le mot ; il est aussi rendu dans les
     modèles, le Drive et la conformité, où rien ne le dit. Le nom de la
     carte de la fiche, celui du PDF et du serveur
     (`signature_electronique.LIBELLES_DOCUMENT`). */
  rapport_lcb_ft: "Contrôle LCB-FT client",
  questionnaire_esg: libelleQuestionnaireSigne("esg"),
  bilan_patrimonial: "Bilan patrimonial",
  lcb_ft_affaire: "Contrôle LCB-FT de l'affaire",
};

/* GET /crm/analytics/classements */


/* Bornes réellement appliquées par le serveur (mois calendaire courant
   quand aucune n'est envoyée). */

/* GET /crm/analytics/bilan-conseiller */

/* Enrichissement des coordonnées d'un lead */

/* Enrichissement des coordonnées en masse */

/* GET /crm/anniversaires-du-jour */

/* Analyse des rendez-vous. Le back transcrit l'audio,
   analyse le transcript, remplit lui-même le bilan patrimonial, appende le
   résumé au compte rendu du rendez-vous et alimente le portrait
   « Connaissance client ». Le front ne fait que déposer, puis recharger. */

export type CertitudeAnalyse = "affirme" | "approximatif" | "suppose";

export const LIBELLES_CERTITUDE: Record<CertitudeAnalyse, string> = {
  affirme: "Affirmé",
  approximatif: "Approximatif",
  suppose: "Supposé",
};

/** `champ` : clé de FicheData en dot-path (« personne1.profession »,
 *  « impotRevenu », « q1Risque »). Libellés français : lib/champs-bilan.ts. */
export interface ChampAnalyse {
  champ: string;
  valeur: string;
  certitude: CertitudeAnalyse;
  /** Nulle quand le modèle n'a pas de citation exploitable : l'italique
   *  ne s'affiche que si elle est présente. */
  citation: string | null;
}

export interface PropositionAnalyse extends ChampAnalyse {
  proposition_id: string;
}

export interface ConflitAnalyse {
  proposition_id: string;
  champ: string;
  valeur_actuelle: string | null;
  valeur_proposee: string;
  certitude: CertitudeAnalyse;
  citation: string | null;
}

export interface AnalyseRendezVousReponse {
  analyse_id: string;
  resume: string;
  connaissance_client: string;
  champs_appliques: ChampAnalyse[];
  a_confirmer: PropositionAnalyse[];
  conflits: ConflitAnalyse[];
  patrimoine_ajoute: number;
  /** Voies audio et PDF : le texte que le serveur a transcrit (audio) ou
   *  extrait (couche texte du PDF). Absent en voie texte, où le front l'a
   *  déjà. */
  transcript?: string;
}

/* GET /personnes/{id}/propositions-extraction : les champs extraits
   d'une pièce déposée, que le CGP accepte un à un. */

export type StatutPropositionExtraction = "proposee" | "acceptee" | "refusee";

export interface PropositionExtraction {
  id: string;
  piece_id: string;
  nom_fichier: string;
  /** Clé visée : dot-path FicheData quand `champ_cible`, nom métier sinon
   *  (« plafond_epargne_retraite », « annee_revenus »...). */
  champ: string;
  champ_cible: boolean;
  valeur: string;
  statut: StatutPropositionExtraction;
  cree_le: string;
  traite_le: string | null;
}

/* GET /personnes/{id}/propositions-transcript */

export type StatutPropositionTranscript = "a_confirmer" | "conflit";

export interface PropositionTranscript {
  id: string;
  champ: string;
  valeur: string;
  /** Renseignée quand statut = conflit (valeur déjà saisie dans le bilan). */
  valeur_actuelle: string | null;
  /** Nulle quand le modèle n'a pas de citation exploitable. */
  citation: string | null;
  /** Le serveur sert toujours une certitude (défaut « supposé ») ; nulle
   *  tolérée, le bandeau garde une garde de rendu. */
  certitude: CertitudeAnalyse | null;
  statut: StatutPropositionTranscript;
  date_rdv: string;
}

/* POST /propositions-transcript/{id} */

export type ActionPropositionTranscript = "adopter" | "ecarter" | "confirmer";

/* KPIs prospection (onglet KPIs) */

/* KPIs analyse commerciale (onglet KPIs) */
