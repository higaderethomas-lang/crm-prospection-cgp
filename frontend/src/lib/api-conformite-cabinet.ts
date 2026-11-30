/**
 * Conformité du cabinet, par agrément. Routes en `/cabinets/{id}/...`. Les
 * formes ci-dessous miroitent EXACTEMENT le JSON du serveur (service
 * d'évaluation + `routers/conformite_cabinet.py`) : une pièce ne compte
 * qu'une fois `validee` par le CGP, rien n'est opposable avant.
 */
import { requete } from "@/lib/api-core";
import { telechargerDocument } from "@/lib/telechargement";

export type StatutLigne =
  | "conforme" | "a_renouveler" | "perime" | "manquant" | "non_conforme" | "incomplet";

export type VerdictConformite = "conforme" | "non_conforme" | "a_declarer";

/** Une personne (formation, casier) ou un partenaire : `utilisateur_id` est
 *  porté par toute ligne par personne (geste de dépôt, personne à prévenir) ;
 *  `progression` par la formation (heures de l'année en cours). */
export interface DetailLigne {
  libelle: string;
  statut: StatutLigne;
  raisons: string[];
  piece_id: string | null;
  utilisateur_id?: string | null;
  /** Convention partenaire : l'assureur à qui le geste de dépôt s'adresse. */
  assureur_id?: string | null;
  /** Formation : « 2026 : 6 h sur 15 h », l'année en cours (non jugée). */
  progression?: string | null;
}

export interface LigneEvaluee {
  code: string;
  libelle: string;
  statut: StatutLigne;
  raisons: string[];
  piece_id: string | null;
  depose_le: string | null;
  date_expiration: string | null;
  detail: DetailLigne[];
}

export interface BlocEvalue {
  code: string;
  libelle: string;
  lignes: LigneEvaluee[];
  conformes: number;
  total: number;
}

export type CategorieOriasAssurance = "coa" | "ma" | "mia";

/** Les associations CIF agréées par l'AMF (`AssociationCifEnum`). */
export type AssociationCif = "cncef" | "cncgp" | "anacofi" | "compagnie_cgp_cif" | "autre";

/** Les conditions de la mission CIF (`ConditionsMissionCif`) : celles du
 *  cabinet par défaut, ou celles d'un client (`dossier.donnees.mission_cif`). */
export interface ConditionsMissionCif {
  mode_remuneration: "honoraires" | "commissions" | "mixte";
  honoraires_montant: string;
  duree_mois: number;
  suivi_periodique: boolean;
}

/** Les modes de rémunération de la mission CIF, dans l'ordre des écrans. */
export const MODES_MISSION_CIF: Array<[ConditionsMissionCif["mode_remuneration"], string]> = [
  ["honoraires", "Honoraires"], ["commissions", "Commissions"], ["mixte", "Honoraires et commissions"],
];

/** CIF, COA et carte T ; pas d'IOBSP. Les champs CIF sont facultatifs au
 *  type : un serveur antérieur au statut CIF ne les sert pas, ils valent
 *  alors « pas de CIF ». */
export interface AgrementsCabinet {
  agrement_cif?: boolean;
  association_cif?: AssociationCif | null;
  numero_adherent_cif?: string | null;
  /** Requis avec le CIF : indépendant ou non (article L. 541-8-1 du CMF). */
  conseil_cif_independant?: boolean | null;
  agrement_coa: boolean;
  agrement_carte_t: boolean;
  categorie_orias_assurance: CategorieOriasAssurance | null;
  association: string | null;
  encaisse_des_fonds: boolean;
  categorie_courtier: "a" | "b" | "c" | null;
  niveau_conseil: 1 | 2 | 3 | null;
  evaluation_periodique_souscrite: boolean;
  assureurs_plus_33_pct: string[];
}

export interface EvaluationCabinet {
  agrements: string[];
  blocs: BlocEvalue[];
  conformes: number;
  total: number;
  verdict: VerdictConformite;
  cabinet: AgrementsCabinet & {
    agrements_declares_le: string | null;
    /** Dernier changement de statut : les DER et lettres de mission signés
     *  avant lui sont « à mettre à jour ». */
    statuts_modifies_le?: string | null;
    conditions_mission_cif?: ConditionsMissionCif | null;
  };
  /** Le cadre proposé par défaut à la déclaration (les valeurs qui
   *  pré-remplissent le formulaire et que `hors_cadre` compare). */
  cadre_par_defaut: {
    categorie_orias_assurance: CategorieOriasAssurance;
    categorie_courtier: "a" | "b" | "c";
    niveau_conseil: 1 | 2 | 3;
    evaluation_periodique_souscrite: boolean;
  };
  /** Le courtier mandant, quand le cabinet en a un ; nul sinon. */
  mandant: { nom: string; orias: string; association: string } | null;
  hors_cadre: string[];
  /** La lecture des pièces par IA est-elle branchée (clé Mistral posée côté
   *  serveur) ? Sans elle, une pièce se dépose et se saisit à la main. */
  ia_disponible: boolean;
}

/** Corps du PUT agréments : complet (le serveur remplace tout). */
export type CorpsAgrements = AgrementsCabinet;

export interface LecturePiece {
  piece_id: string;
  code: string;
  mode: "ocr" | "manuel";
  valeurs_lues: Record<string, unknown>;
  controles: string[];
}

export interface CorpsValidation {
  valeurs: Record<string, unknown>;
  date_document?: string | null;
  date_expiration?: string | null;
  heures?: number | null;
  statuts_couverts?: string[] | null;
}

export type EtatPiece = "lue" | "validee" | "archivee";

export interface PieceArchive {
  piece_id: string;
  code: string;
  libelle: string;
  nom_fichier: string;
  depose_le: string;
  date_expiration: string | null;
  archivee_le: string | null;
  utilisateur_nom: string | null;
}

/** Clé TanStack de l'évaluation : invalidée après tout geste d'écriture. */
export const cleConformiteCabinet = (cabinetId: string) =>
  ["conformite-cabinet", cabinetId] as const;

export function lireConformite(cabinetId: string): Promise<EvaluationCabinet> {
  return requete<EvaluationCabinet>(`/cabinets/${cabinetId}/conformite`);
}

export function declarerAgrements(
  cabinetId: string,
  corps: CorpsAgrements,
): Promise<EvaluationCabinet> {
  return requete<EvaluationCabinet>(`/cabinets/${cabinetId}/agrements`, {
    method: "PUT",
    body: JSON.stringify(corps),
  });
}

/** Lecture d'une pièce déposée : la pièce naît `lue` (brouillon), rien n'est
 *  écrit sur la fiche avant `validerPiece`. Sans IA, `mode: "manuel"` et rien
 *  de lu. 503 `ocr_indisponible` : rejouable. */
export function lirePiece(
  cabinetId: string,
  code: string,
  fichier: File,
  options: { utilisateurId?: string; assureurId?: string } = {},
): Promise<LecturePiece> {
  const corps = new FormData();
  corps.append("fichier", fichier);
  corps.append("code", code);
  if (options.utilisateurId) corps.append("utilisateur_id", options.utilisateurId);
  if (options.assureurId) corps.append("assureur_id", options.assureurId);
  return requete<LecturePiece>(`/cabinets/${cabinetId}/pieces/lecture`, {
    method: "POST",
    body: corps,
  });
}

/** Dépôt groupé : un fichier par appel. `range` : le
 *  brouillon `lue` existe (`piece_id`) ; `a_ranger` : rien n'est stocké, le
 *  CGP choisit le type (`lirePiece`). */
export interface RangementPiece {
  nom_fichier: string;
  statut: "range" | "a_ranger";
  piece_id: string | null;
  code: string | null;
  utilisateur_id: string | null;
  assureur_id: string | null;
  certitude: "sure" | "a_confirmer";
  candidats: string[];
  motif: string | null;
  mode: "ocr" | "manuel" | null;
  valeurs_lues: Record<string, unknown>;
  controles: string[];
}

export function rangerPiece(cabinetId: string, fichier: File): Promise<RangementPiece> {
  const corps = new FormData();
  corps.append("fichier", fichier);
  return requete<RangementPiece>(`/cabinets/${cabinetId}/pieces/rangement`, {
    method: "POST",
    body: corps,
  });
}

export function validerPiece(
  cabinetId: string,
  pieceId: string,
  corps: CorpsValidation,
): Promise<EvaluationCabinet> {
  return requete<EvaluationCabinet>(
    `/cabinets/${cabinetId}/pieces/${pieceId}/validation`,
    { method: "POST", body: JSON.stringify(corps) },
  );
}

/** Retire un brouillon `lue` (204). Refusé (409) sur une pièce validée. */
export function abandonnerLecture(cabinetId: string, pieceId: string): Promise<void> {
  return requete<void>(`/cabinets/${cabinetId}/pieces/${pieceId}`, { method: "DELETE" });
}

export function listerArchives(
  cabinetId: string,
  etat: EtatPiece = "archivee",
): Promise<{ elements: PieceArchive[] }> {
  return requete<{ elements: PieceArchive[] }>(
    `/cabinets/${cabinetId}/pieces?etat=${etat}`,
  );
}

export function telechargerPieceCabinet(
  cabinetId: string,
  pieceId: string,
  nom: string,
): Promise<void> {
  return telechargerDocument(`/cabinets/${cabinetId}/pieces/${pieceId}/fichier`, {
    repli: nom,
    erreur: { code: "piece_indisponible", message: "Téléchargement de la pièce impossible." },
  });
}

/** Lignes calculées sans pièce (bloc conseil) : leur geste ouvre la
 *  déclaration des agréments, pas un dépôt. `assureurs_der` n'a aucun geste ici :
 *  il se gère dans « Mes assureurs ». */
export const LIGNES_DECLARATION = new Set(["cadre_declare", "combinaison", "assureurs_33_pct", "cadre_mandant"]);
export const LIGNES_SANS_GESTE = new Set(["assureurs_der"]);

/** Ce que le cabinet doit traiter, d'un coup d'oeil : les lignes hors
 *  `conforme`, et parmi elles celles à renouveler avec leur échéance. Compte
 *  des LIGNES, pas des personnes du détail. */
export function synthese(evaluation: EvaluationCabinet): {
  aTraiter: number; aRenouveler: LigneEvaluee[];
} {
  const lignes = evaluation.blocs.flatMap((b) => b.lignes);
  return {
    aTraiter: lignes.filter((l) => l.statut !== "conforme").length,
    aRenouveler: lignes.filter((l) => l.statut === "a_renouveler"),
  };
}

/* Les assureurs du cabinet : le référentiel minimal que la conformité (ligne
   « conventions partenaires ») et le DER lisent. Aucune gamme ni produit. */

export interface AssureurCabinet {
  id: string;
  nom: string;
  actif: boolean;
}

export const cleAssureursCabinet = (cabinetId: string) =>
  ["assureurs-cabinet", cabinetId] as const;

export function listerAssureursCabinet(cabinetId: string): Promise<{ elements: AssureurCabinet[] }> {
  return requete<{ elements: AssureurCabinet[] }>(`/cabinets/${cabinetId}/assureurs`);
}

/** 409 `assureur_existant` : le nom est déjà dans la liste (sans casse ni accents). */
export function ajouterAssureurCabinet(cabinetId: string, nom: string): Promise<AssureurCabinet> {
  return requete<AssureurCabinet>(`/cabinets/${cabinetId}/assureurs`, {
    method: "POST",
    body: JSON.stringify({ nom }),
  });
}

export function retirerAssureurCabinet(cabinetId: string, assureurId: string): Promise<void> {
  return requete<void>(`/cabinets/${cabinetId}/assureurs/${assureurId}`, { method: "DELETE" });
}
