/**
 * Suivi des signatures : les documents de conformité client partis en
 * signature, en cours ou signés récemment. La relance est celle de l'enveloppe
 * qui porte le document (`POST /enveloppes-signature/{id}/relancer`).
 */
import { requete } from "@/lib/api";

export type VueSuiviSignatures = "en_cours" | "signees" | "a_mettre_a_jour";

export interface LigneSuiviSignature {
  document_id: string;
  type: string;
  libelle: string;
  personne: { id: string; nom: string; prenom: string | null; statut: string; nature: string };
  conseiller_nom: string | null;
  /** L'enveloppe en vol qui porte le document ; null dans « signées ». */
  enveloppe_id: string | null;
  envoyee_le: string | null;
  signe_le: string | null;
  date_limite: string | null;
  en_retard: boolean;
  nb_signataires: number;
  nb_signes: number;
  derniere_relance_le: string | null;
  /** Jours depuis l'envoi ou la dernière relance ; null hors « en cours ». */
  jours_sans_reponse: number | null;
  /** Calculé au serveur : 5 jours sans réponse et un signataire joignable. */
  a_relancer: boolean;
  /** DER ou lettre de mission signé avant le dernier changement de statut du
   *  cabinet. Un signal, jamais un blocage ; facultatif au type (serveur
   *  antérieur). */
  a_mettre_a_jour?: boolean;
}

export interface SuiviSignatures {
  elements: LigneSuiviSignature[];
  total: number;
  nb_a_relancer: number;
}

export function lireSuiviSignatures(vue: VueSuiviSignatures): Promise<SuiviSignatures> {
  return requete<SuiviSignatures>(`/signatures/suivi?vue=${vue}`);
}

/** Un mail au premier signataire en attente de l'enveloppe. */
export function relancerSignature(enveloppeId: string): Promise<{ destinataire: string }> {
  return requete<{ destinataire: string }>(
    `/enveloppes-signature/${enveloppeId}/relancer`,
    { method: "POST" },
  );
}
