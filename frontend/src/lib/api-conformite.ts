/**
 * Client d'API de la conformité client : rappels du mail de rendez-vous.
 */
import { requete } from "@/lib/api-core";

/* L'annexe de frais jointe à la signature */

/** Ce qui partira - ou non - avec le rapport de conseil. `motif` :
 *  `contrat_inconnu` (le dossier ne designe aucun contrat de la gamme) ou
 *  `annexe_absente` (le contrat est connu, la gamme n'a pas son annexe).
 *  Les deux se corrigent, et pas au meme endroit. */
export interface AnnexeFrais {
  disponible: boolean;
  motif: string | null;
  produit: string | null;
  nom_fichier: string | null;
}

/** Les lignes de rappel du mail de rendez-vous, par étape
 *  (« À faire signer suite au RDV : ... »). Servies pour que
 *  `PreparerMailRdv` n'en porte plus de copie en dur : le retrait de RLAB3
 *  a dû se faire aux deux endroits, le premier oubli aurait annoncé un
 *  document disparu. Statiques : un seul chargement par session suffit. */
export function rappelsMailConformite(): Promise<{ lignes: Record<string, string> }> {
  return requete<{ lignes: Record<string, string> }>(`/conformite-etapes/rappels-mail`);
}

/* Tableau de bord de la conformité */

export interface OperationATraiter {
  operation_id: string;
  type: string;
  etape: string;
  montant: number | null;
  client: string;
  /** Le client à ouvrir (le dirigeant pour un contrat de société). */
  personne_id: string | null;
  contrat: string;
  depuis_jours: number;
}

export interface CabinetATraiter {
  cabinet_id: string;
  cabinet_nom: string;
  operations_en_cours: number;
  nb_en_conformite: number;
  nb_a_contre_signer: number;
  en_conformite: OperationATraiter[];
  a_contre_signer: OperationATraiter[];
}

