/**
 * Client d'API du périmètre Administration. Une fonction par endpoint
 * d'administration, types alignés sur ses corps de réponse.
 *
 * ApiError reste la classe d'erreur unique du front.
 */
import type { ListeElements } from "@/lib/api-types";
import { requete } from "@/lib/api-core";
import type { AssociationCif, ConditionsMissionCif } from "@/lib/api-conformite-cabinet";

/* Les erreurs se traduisent par `messageErreur` (`lib/erreurs.ts`), pas par
 * une copie locale.
 *
 * Ce qu'il apporte : il traduit le MOTIF de Pydantic, pas le nom du champ. `PATCH` avec
 * `{"rcp_montant_annee": -5}` rend `Input should be greater than or equal to
 * 0`, que la copie locale servait tel quel, en anglais, dans une interface
 * française ; `messageErreur` rend « rcp_montant_annee doit valoir au moins
 * 0. ». Le nom du champ, lui, reste technique tant qu'il n'est pas dans
 * `CHAMPS_FR` ou passé en `libelles` par l'écran.
 *
 * Il garde la phrase du serveur sur un 422 quand c'est elle qui porte
 * l'information (« Fichier trop volumineux (10 Mo maximum). ») et ne la jette
 * que sur le 422 générique de Pydantic. */

/* Énumérations */

type RoleCabinet = "conseiller" | "titulaire" | "assistante" | "responsable_conformite";
export type StatutCabinet = "actif" | "inactif";

/* Objets de réponse */

interface CabinetElement {
  id: string;
  nom: string;
  statut: StatutCabinet;
  agrement_coa: boolean;
  agrement_carte_t: boolean;
  /** Statut CIF. Facultatif au type : un serveur antérieur ne le sert pas,
   *  il vaut alors « pas de CIF ». */
  agrement_cif?: boolean;
  reseau_id: string;
  created_at: string;
  updated_at: string;
}

// Identité juridique du cabinet, nulle tant que personne ne l'a saisie.
export interface CabinetDetail extends CabinetElement {
  /** Le lecteur peut-il écrire cette fiche : admin groupe
   *  ou titulaire, calculé par la règle même de la garde serveur. L'écran
   *  n'offre « Modifier » que sur ce booléen, il ne recopie pas la règle. */
  modifiable: boolean;
  // `nom` est la raison sociale ; le nom commercial est le nom d'usage, celui
  // que les documents réglementaires impriment quand il est renseigné.
  // Nul = le cabinet n'en a pas.
  nom_commercial: string | null;
  siren: string | null;
  forme_juridique: string | null;
  adresse: string | null;
  telephone: string | null;
  email: string | null;
  code_orias: string | null;
  numero_cncef: string | null;
  rcp_assureur: string | null;
  rcp_numero_police: string | null;
  rcp_date_expiration: string | null;
  /** La RC pro en tableau sur le DER : plafonds par sinistre et
   *  par année, début de la période de garantie. Facultatifs. */
  rcp_montant_sinistre: number | null;
  rcp_montant_annee: number | null;
  rcp_date_debut: string | null;
  date_adhesion: string | null;
  // La fiche DER :
  // ce que le document d'entrée en relation exige de plus. `fiche_der` dit
  // ce qui manque ; le DER est bloqué tant que la liste n'est pas vide.
  rcs: string | null;
  capital_social: number | null;
  code_naf: string | null;
  site_internet: string | null;
  categorie_courtier: CategorieCourtier | null;
  niveau_conseil: NiveauConseil | null;
  liens_financiers: string | null;
  encaisse_des_fonds: boolean;
  garantie_financiere_assureur: string | null;
  garantie_financiere_numero: string | null;
  /** Les modes retenus : plusieurs par cabinet, jamais
   *  vide. Remplace le mode scalaire, `combinaison` n'existe plus. */
  modes_remuneration: ModeRemuneration[];
  remuneration_precision: string | null;
  /** Les sur-commissions. La mention servie est celle qui
   *  s'imprimera dans le DER : le texte du cabinet, ou le défaut du
   *  produit. Jamais vide. */
  percoit_sur_commissions: boolean;
  mention_sur_commissions: string;
  reclamation_adresse: string | null;
  reclamation_email: string | null;
  reclamation_responsable: string | null;
  reclamation_procedure_url: string | null;
  mediateur_nom: string | null;
  mediateur_adresse: string | null;
  mediateur_email: string | null;
  mediateur_site: string | null;
  rgpd_responsable: string | null;
  rgpd_dpo: string | null;
  fiche_der: FicheDer;
  /* Le statut CIF (facultatifs au type, comme `agrement_cif`). Les statuts
     se déclarent par `PUT /cabinets/{id}/agrements` ; les conditions de
     mission et la RTO, réglages du cabinet, passent par le PATCH. */
  association_cif?: AssociationCif | null;
  numero_adherent_cif?: string | null;
  conseil_cif_independant?: boolean | null;
  conditions_mission_cif?: ConditionsMissionCif | null;
  rto_remuneration?: RtoRemuneration | null;
  rto_bareme?: LigneBaremeRto[];
  statuts_modifies_le?: string | null;
}

export type RtoRemuneration = "aucune" | "honoraires";

/** Une ligne du barème de la RTO, imprimée en annexe de la convention. */
export interface LigneBaremeRto {
  libelle: string;
  montant: string;
}

export type CategorieCourtier = "a" | "b" | "c";
export type NiveauConseil = 1 | 2 | 3;
export type ModeRemuneration = "honoraires" | "commission" | "autre";

interface FicheDer {
  complete: boolean;
  manquants: { champ: string; libelle: string }[];
}

export interface MonCabinet extends CabinetDetail {
  mon_role: RoleCabinet;
}

/* Corps de requête */

export interface PatchCabinetCorps {
  nom?: string;
  statut?: StatutCabinet;
  agrement_coa?: boolean;
  agrement_carte_t?: boolean;
  // Identité : `null` efface, une chaîne vide vaut effacement.
  nom_commercial?: string | null;
  forme_juridique?: string | null;
  siren?: string | null;
  adresse?: string | null;
  telephone?: string | null;
  email?: string | null;
  code_orias?: string | null;
  numero_cncef?: string | null;
  rcp_assureur?: string | null;
  rcp_numero_police?: string | null;
  rcp_date_expiration?: string | null;
  rcp_montant_sinistre?: number | null;
  rcp_montant_annee?: number | null;
  rcp_date_debut?: string | null;
  date_adhesion?: string | null;
  // La fiche DER : même porte. `encaisse_des_fonds` et `modes_remuneration`
  // ne s'effacent pas (ils ont un défaut).
  rcs?: string | null;
  capital_social?: number | null;
  code_naf?: string | null;
  site_internet?: string | null;
  categorie_courtier?: CategorieCourtier | null;
  niveau_conseil?: NiveauConseil | null;
  liens_financiers?: string | null;
  encaisse_des_fonds?: boolean;
  garantie_financiere_assureur?: string | null;
  garantie_financiere_numero?: string | null;
  modes_remuneration?: ModeRemuneration[];
  remuneration_precision?: string | null;
  percoit_sur_commissions?: boolean;
  // Vide ou `null` : retour au texte par défaut.
  mention_sur_commissions?: string | null;
  reclamation_adresse?: string | null;
  reclamation_email?: string | null;
  reclamation_responsable?: string | null;
  reclamation_procedure_url?: string | null;
  mediateur_nom?: string | null;
  mediateur_adresse?: string | null;
  mediateur_email?: string | null;
  mediateur_site?: string | null;
  rgpd_responsable?: string | null;
  rgpd_dpo?: string | null;
  // Titulaire et assistante : les conditions de la mission CIF et la RTO.
  conditions_mission_cif?: ConditionsMissionCif | null;
  rto_remuneration?: RtoRemuneration | null;
  rto_bareme?: LigneBaremeRto[];
}

/* Stats */

/* Cabinets */

export function modifierCabinetAdmin(
  id: string,
  corps: PatchCabinetCorps,
): Promise<CabinetDetail> {
  return requete<CabinetDetail>(`/administration/cabinets/${id}`, {
    method: "PATCH",
    body: JSON.stringify(corps),
  });
}

/* Utilisateurs */

/* Rôles personnalisés */

/* MonCabinet */

export function mesCabinets(): Promise<ListeElements<MonCabinet>> {
  return requete<ListeElements<MonCabinet>>(`/administration/mes-cabinets`);
}

/* Conformité des cabinets du périmètre : l'onglet
   Cabinets de l'écran Contrôle Conformité. Tout est mesuré au serveur, les
   moins conformes en premier. */


/* Business du réseau */

