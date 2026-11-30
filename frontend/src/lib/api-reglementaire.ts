/**
 * Client d'API du dossier réglementaire : les documents des Templates
 * réglementaires. `der` et `kyc` gardent leur valeur d'API, l'affichage
 * passe par LIBELLES_TYPE_REGLEMENTAIRE (uniformité fiche / Conformité).
 * Certains types ne servent plus d'écran mais restent au type pour les
 * documents déjà en base.
 */
import { requete } from "@/lib/api";
import {
  LIBELLES_DOCUMENT_CONFORMITE, TOUS_TYPES_CONFORMITE,
  type TypeDocumentConformite,
} from "@/lib/api-types";
import { ouvrirDocument, telechargerDocument } from "@/lib/telechargement";
import { API_BASE_URL } from "@/lib/api-core";
import { jetonAcces } from "@/lib/auth";
import { erreurDeReponse } from "@/lib/api-base-client";
import type { ConditionsMissionCif } from "@/lib/api-conformite-cabinet";

export type TypeDocumentReglementaire =
  | "der"
  | "lettre_mission"
  | "kyc"
  | "rapport_adequation"
  | "rapport_lcb_ft"
  | "questionnaire_esg"
  // Migration 0109.
  | "bilan_patrimonial"
  | "lcb_ft_affaire"
  // Le point annuel du contrat (migration 0121).
  | "suivi_annuel"
  // Le questionnaire de risque du contrat, signable (migration 0122).
  | "questionnaire_risque"
  // Le rapport annuel des arbitrages réalisés sous mandat.
  | "rapport_arbitrage_annuel"
  // Le mandat d'arbitrage lui-même (migration 0152).
  | "mandat_arbitrage"
  // La mention de non-conseil d'un retrait (migration 0187), pas encore servie.
  | "mention_non_conseil"
  // La convention de réception-transmission d'ordres : cabinets CIF seuls,
  // facultative par client (422 `statut_cif_requis` sinon).
  | "convention_rto";

/* Un template de la liste -> son type d'API. `der` et `kyc` sont
   les valeurs stockées d'entree_relation et connaissance_client ;
   `rapport_adequation` est le "Rapport de conseil" de la liste (même
   document, acté par la migration 0037 côté conformité). Record
   exhaustif : un 7e template ajouté à la liste casse
   la compilation ici au lieu de manquer en silence dans la fiche. */
export const TYPE_REGLEMENTAIRE_PAR_TEMPLATE: Record<
  TypeDocumentConformite, TypeDocumentReglementaire
> = {
  entree_relation: "der",
  rapport_conseil: "rapport_adequation",
  connaissance_client: "kyc",
  lettre_mission: "lettre_mission",
  rapport_lcb_ft: "rapport_lcb_ft",
  questionnaire_esg: "questionnaire_esg",
  /* Les deux neufs portent le MÊME nom des deux côtés : la divergence
     historique (entree_relation/der, connaissance_client/kyc) est un legs
     de la migration 0037, pas une règle à perpétuer. */
  bilan_patrimonial: "bilan_patrimonial",
  lcb_ft_affaire: "lcb_ft_affaire",
};

/* Libellés d'affichage, dérivés de la MÊME source que la liste des
   Templates réglementaires de la Conformité : si un libellé change là-bas,
   tous les écrans suivent sans réécriture. */
const LIBELLES_TYPE_REGLEMENTAIRE = {
  ...Object.fromEntries(
    TOUS_TYPES_CONFORMITE.map((template) => [
      TYPE_REGLEMENTAIRE_PAR_TEMPLATE[template],
      LIBELLES_DOCUMENT_CONFORMITE[template],
    ]),
  ),
  /* Le suivi annuel n'est PAS un document de la checklist : il
     n'est pas obligatoire (Templates réglementaires, « Fiche de suivi
     annuel »). Son libellé est donc posé ici, et pas dérivé de
     TOUS_TYPES_CONFORMITE, sinon il entrerait dans le dénominateur des
     enveloppes et un dossier complet se dirait incomplet. */
  suivi_annuel: "Fiche de suivi annuel",
  /* Le questionnaire de risque du contrat (migration 0122), signable :
     par produit, hors du dénominateur des enveloppes pour la même raison. */
  questionnaire_risque: "Questionnaire de profil de risque",
  /* Le rapport annuel des arbitrages (migration 0152) : hors du
     dénominateur des enveloppes, même raison que le suivi annuel. */
  rapport_arbitrage_annuel: "Rapport annuel des arbitrages",
  /* Le mandat d'arbitrage (migration 0152) : même raison. */
  mandat_arbitrage: "Mandat d'arbitrage",
  mention_non_conseil: "Mention de non-conseil",
  /* Hors de la checklist (`TOUS_TYPES_CONFORMITE`) : facultative, et
     proposée aux seuls cabinets CIF. Même nom qu'au serveur. */
  convention_rto: "Convention de réception-transmission d'ordres",
} as Record<TypeDocumentReglementaire, string>;

/* LE NOM DU RAPPORT SUIT LE CABINET : la
   table ci-dessus dit le nom sans cabinet, ces deux fonctions posent celui de
   `/moi` (`useNomRapport`) sur les types `rapport_adequation` et
   `rapport_conseil`. Seul l'affichage change, jamais le type. */
export function libellesTypeReglementaire(
  nomRapport: string,
): Record<TypeDocumentReglementaire, string> {
  return { ...LIBELLES_TYPE_REGLEMENTAIRE, rapport_adequation: nomRapport };
}

export type StatutDocumentGenere =
  | "brouillon"
  | "finalise"
  | "envoye_signature"
  | "signe"
  | "refuse";

export const LIBELLES_STATUT_DOCUMENT: Record<StatutDocumentGenere, string> = {
  brouillon: "Brouillon",
  finalise: "Finalisé",
  envoye_signature: "Envoyé en signature",
  signe: "Signé",
  refuse: "Refusé",
};

/** Un signataire attendu sur un document. `signe_le` nul = il n'a
 *  pas encore signé : c'est le dénominateur du « un sur deux ». */
interface Signataire {
  id: string;
  personne_id: string | null;
  nom: string;
  email: string | null;
  signe_le: string | null;
}

export interface DocumentGenere {
  id: string;
  personne_id: string;
  type: TypeDocumentReglementaire;
  /** Nul dans la LISTE d'une personne : `useContenuDocument`
   *  le lit document par document. */
  contenu_html: string | null;
  statut: StatutDocumentGenere;
  genere_le: string;
  finalise_le: string | null;
  signe_le: string | null;
  /* Cycle de signature. `en_retard` est
     CALCULÉ AU SERVEUR : c'est lui qui décide qu'il faut relancer, jamais
     le navigateur (une règle opposable ne vit pas dans le front). */
  date_limite_signature: string | null;
  signataires: Signataire[];
  nb_signes: number;
  nb_signataires: number;
  en_retard: boolean;
  /** L'exemplaire signé déposé à la main (la version signée fait foi dès
   *  qu'elle existe). Facultatifs dans le type, comme
   *  `diligences_transmission`. */
  exemplaire_signe_depose_le?: string | null;
  /** Le serveur dit si le dépôt se propose : signature constatée à la main,
   *  exemplaire pas encore déposé. */
  depot_exemplaire_possible?: boolean;
  /** DER ou lettre de mission signé avant le dernier changement de statut
   *  du cabinet : à refaire signer. Un signal calculé au serveur, jamais un
   *  blocage. Facultatif au type, comme les deux précédents. */
  a_mettre_a_jour?: boolean;
}

/* Les conditions de la mission CIF d'un client : `dossier.donnees.mission_cif`,
   lues avec celles du cabinet qui pré-remplissent l'écran. */

export interface MissionCifClient {
  /** Le cabinet du client est-il CIF : sans lui, ni conditions de mission
   *  ni convention RTO (la liste des documents le dit aussi). */
  cabinet_cif: boolean;
  conseil_cif_independant: boolean | null;
  conditions_cabinet: ConditionsMissionCif | null;
  conditions_client: ConditionsMissionCif | null;
}

export function lireMissionCif(personneId: string): Promise<MissionCifClient> {
  return requete<MissionCifClient>(`/personnes/${personneId}/mission-cif`);
}

/** 422 `statut_cif_requis` hors CIF ; 422 `champs_invalides` quand un
 *  conseil indépendant n'est pas rémunéré par honoraires. */
export function enregistrerMissionCif(
  personneId: string,
  conditions: ConditionsMissionCif,
): Promise<MissionCifClient> {
  return requete<MissionCifClient>(`/personnes/${personneId}/mission-cif`, {
    method: "PUT",
    body: JSON.stringify(conditions),
  });
}


/* Forme fermée de dossier_reglementaire.donnees. Portée
   uniquement par ce type TS, comme FicheData pour fiche_patrimoniale :
   aucune validation champ par champ côté serveur. */

/* `type` (alias), pas `interface` : un alias d'objet obtient une signature
   d'index implicite dans les comparaisons structurelles, ce qui le rend
   assignable à `Record<string, unknown>` (paramètre de
   `enregistrerDossierReglementaire`) sans double cast côté appelant. Une
   `interface` ne l'est pas (bug TS connu, cf. microsoft/TypeScript#15300). */

/* 13.1-13.2 Dossier réglementaire */

/* 13.3-13.5 Documents generes */

export function creerDocumentGenere(
  personneId: string,
  type: TypeDocumentReglementaire,
): Promise<DocumentGenere> {
  return requete<DocumentGenere>(`/personnes/${personneId}/documents-reglementaires`, {
    method: "POST",
    body: JSON.stringify({ type }),
  });
}

/** `cabinet_cif` : le cabinet de la personne est CIF, la lettre CIF et la
 *  convention RTO se proposent. Facultatif au type (serveur antérieur, ou
 *  liste doublée en test) : absent, il vaut « pas de CIF ». */
export function listerDocumentsGeneres(
  personneId: string,
): Promise<{ elements: DocumentGenere[]; cabinet_cif?: boolean }> {
  return requete<{ elements: DocumentGenere[]; cabinet_cif?: boolean }>(
    `/personnes/${personneId}/documents-reglementaires`,
  );
}

/** Un document AVEC son contenu : la liste ne le porte pas (~580 Ko de
 *  HTML par document composé). */
export function lireDocumentGenere(documentId: string): Promise<DocumentGenere> {
  return requete<DocumentGenere>(`/documents-reglementaires/${documentId}`);
}

/* Pas de client pour l'etat annuel du rapport d'adequation : aucun ecran
   ne le lit. La route serveur
   (`GET /personnes/{id}/rapports-adequation-annuels`) reste testee ; la
   reposer ici est un `requete()` de trois lignes le jour ou un ecran la
   redemande. */

/* 13.6-13.8 Edition, finalisation, PDF */

export function editerDocumentGenere(
  documentId: string,
  contenuHtml: string,
): Promise<DocumentGenere> {
  return requete<DocumentGenere>(`/documents-reglementaires/${documentId}`, {
    method: "PATCH",
    body: JSON.stringify({ contenu_html: contenuHtml }),
  });
}

export function finaliserDocumentGenere(documentId: string): Promise<DocumentGenere> {
  return requete<DocumentGenere>(`/documents-reglementaires/${documentId}/finaliser`, {
    method: "POST",
  });
}

/** Recompose un brouillon de document COMPOSÉ (DER, bilan) depuis les
 *  données du moment : un brouillon né vide se régénère au
 *  lieu de se rédiger à la main. */
export function recomposerDocumentGenere(documentId: string): Promise<DocumentGenere> {
  return requete<DocumentGenere>(`/documents-reglementaires/${documentId}/recomposer`, {
    method: "POST",
  });
}

/** Les types que le serveur COMPOSE : leur
 *  brouillon se régénère, il ne se rédige pas. */
export const TYPES_COMPOSES: readonly string[] = [
  "bilan_patrimonial", "der", "rapport_arbitrage_annuel", "mandat_arbitrage",
  "lettre_mission", "rapport_lcb_ft", "lcb_ft_affaire", "convention_rto",
];

/** Telecharge le PDF du document, sans rien ouvrir ni faire naviguer.
 *
 * Le document tombe dans les telechargements sous le nom que le serveur lui
 * donne (`Content-Disposition`, pose par la route) :
 * « bilan-patrimonial-camille-roux-2026-08-25.pdf ».
 *
 * **Pas d'onglet** (`window.open` puis navigation vers un `blob:`) : le
 * conseiller quitterait la fiche de son client pour un visualiseur PDF, le
 * nom du fichier serait perdu avec le blob, et Safari n'affiche pas un PDF
 * servi de cette facon - onglet blanc, geste apparemment casse. Regle : ce
 * qui dit « telecharger » telecharge (`lib/telechargement.ts`). */
export async function telechargerPdfDocument(documentId: string): Promise<void> {
  await telechargerDocument(`/documents-reglementaires/${documentId}/pdf`, {
    repli: "document.pdf",
    erreur: {
      code: "pdf_indisponible",
      message: "Erreur de telechargement du PDF.",
    },
  });
}

/** Ouvre le PDF du document dans un nouvel onglet, sans rien télécharger.
 *
 *  Le geste JUMEAU du précédent : on montre
 *  le document au client en face de soi, ou on le range dans ses fichiers.
 *  Les deux boutons vivent côte à côte, aucun ne remplace l'autre. */
export function ouvrirPdfDocument(
  documentId: string,
  /** Le nom du document, porté par l'onglet le temps du chargement :
   *  sans lui, il s'ouvre blanc et sans titre. */
  titre?: string,
): Promise<void> {
  return ouvrirDocument(
    `/documents-reglementaires/${documentId}/pdf`,
    { code: "pdf_indisponible", message: "Le PDF n'a pas pu être ouvert." },
    titre,
  );
}

/* 13.9-13.11 Signature */

/** Dépose l'exemplaire signé d'un document signé hors outil : il devient le
 *  PDF servi. Une fois : 409 au second. */
export async function deposerExemplaireSigne(
  documentId: string,
  fichier: File,
): Promise<DocumentGenere> {
  const corps = new FormData();
  corps.append("fichier", fichier);
  const jeton = await jetonAcces();
  const reponse = await fetch(
    `${API_BASE_URL}/documents-reglementaires/${documentId}/exemplaire-signe`,
    {
      method: "POST",
      headers: jeton ? { Authorization: `Bearer ${jeton}` } : {},
      body: corps,
    },
  );
  if (!reponse.ok) {
    throw await erreurDeReponse(reponse, "L'exemplaire signé n'a pas pu être déposé.");
  }
  return (await reponse.json()) as DocumentGenere;
}

/* Pas de `constaterSignature` ni de `relancerSignature` : aucun écran ne
   les appelle, la constatation et la relance passent par l'enveloppe
   (`api-enveloppes`). Les routes serveur restent. */

export function confirmerSignature(
  documentId: string,
  dateSignature: string,
): Promise<DocumentGenere> {
  return requete<DocumentGenere>(
    `/documents-reglementaires/${documentId}/signature/confirmer`,
    { method: "POST", body: JSON.stringify({ date_signature: dateSignature }) },
  );
}

/** Annule un envoi en signature : le
 *  document redevient finalisé, plus rien n'est en attente, il peut repartir
 *  avec d'autres signataires. */
export function annulerEnvoiSignature(documentId: string): Promise<DocumentGenere> {
  return requete<DocumentGenere>(
    `/documents-reglementaires/${documentId}/signature/annuler`,
    { method: "POST" },
  );
}

export function refuserSignature(documentId: string): Promise<DocumentGenere> {
  return requete<DocumentGenere>(
    `/documents-reglementaires/${documentId}/signature/refuser`,
    { method: "POST" },
  );
}
