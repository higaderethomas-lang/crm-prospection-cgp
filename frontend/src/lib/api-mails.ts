/**
 * Envoi immédiat d'un mail depuis la boîte Gmail du CGP.
 *
 * Un seul appel : le back envoie DEPUIS la boîte connectée du CGP
 * et trace la ligne que le journal de la personne affichera. Le
 * sujet et le corps partent tels que la modale les a composés, édités
 * compris : le back ne recompose rien.
 *
 * Les trois refus que l'appelant doit distinguer (le code d'ApiError) :
 * `boite_non_connectee` (409, actionnable : la carte des Réglages),
 * `google_non_configure` (503, rien à faire pour le CGP) et `envoi_echoue`
 * (502, Google a refusé, retenter). Leur message serveur est rédigé pour
 * être affiché tel quel.
 */
import { requete } from "@/lib/api-core";
import type { EtapeOpportunite } from "@/lib/api-types";

/** L'invitation Google Agenda demandée avec le mail. Le créneau est
 *  celui saisi dans la modale, pas celui d'un rendez-vous en base : la
 *  modale de planification compose son mail avant que le rendez-vous
 *  existe. Heure OBLIGATOIRE : un créneau d'agenda sans heure n'existe pas. */
interface AgendaAEnvoyer {
  date_rdv: string;
  heure_rdv: string;
  /** Le Meet ne sert qu'en visio : il se choisit, il ne se déduit jamais. */
  avec_visio: boolean;
  /** L'adresse du rendez-vous en présentiel. PRÉSENTIEL OU
   *  VISIO, JAMAIS LES DEUX : envoyée avec `avec_visio` à vrai, la demande
   *  est refusée (422). */
  adresse?: string;
  /** L'étape du rendez-vous annoncé : elle donne sa
   *  couleur à l'événement, pour que les managers lisent les agendas. */
  etape?: EtapeOpportunite;
}

export interface MailAEnvoyer {
  destinataire: string;
  sujet: string;
  corps: string;
  /** Le rendez-vous que le mail annonce, quand il existe déjà : la modale
   *  de planification compose son mail AVANT que le rendez-vous soit créé,
   *  elle ne l'envoie donc pas. */
  rendez_vous_id?: string;
  /** Absent : aucun événement n'est créé, le mail part seul. */
  agenda?: AgendaAEnvoyer;
}

/** Ce que l'invitation a produit. `motif` renseigné avec
 *  `invitation_creee` à vrai est un cas réel : la visio peut manquer sur un
 *  événement bien créé. Motifs connus : `scope_manquant` (le conseiller a
 *  connecté sa boîte avant l'ajout de l'agenda, il la reconnecte une fois),
 *  `visio_indisponible`, `boite_non_connectee`, `echec`. */
interface ResultatAgenda {
  invitation_creee: boolean;
  lien_visio: string | null;
  motif: string | null;
}

/** La trace posée par l'envoi : c'est la ligne du journal. */
export interface MailEnvoye {
  id: string;
  destinataire: string;
  sujet: string;
  envoye_le: string;
  /** Nul quand aucune invitation n'a été demandée. */
  agenda?: ResultatAgenda | null;
}

export function envoyerMail(
  personneId: string,
  mail: MailAEnvoyer,
): Promise<MailEnvoye> {
  return requete<MailEnvoye>(`/personnes/${personneId}/mails`, {
    method: "POST",
    body: JSON.stringify(mail),
  });
}
