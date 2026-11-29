/**
 * Notifications de l'utilisateur connecté (la cloche). Routes en
 * `/notifications`. Les formes
 * miroitent le JSON du serveur.
 *
 * La cloche liste les 50 plus récentes, lues comprises (non lues mises en
 * avant à l'écran) : on n'envoie donc PAS `?non_lues=true`, qui ne garderait
 * que les non lues. Le compteur `non_lues` porte sur toutes les non lues, au-
 * delà des 50.
 */
import { requete } from "@/lib/api-core";

export interface Notification {
  id: string;
  type: string;
  titre: string;
  corps: string;
  /** Chemin d'application (`/mon-cabinet?onglet=conformite`), ou nul. */
  lien: string | null;
  created_at: string;
  lue_le: string | null;
}

export interface ListeNotifications {
  elements: Notification[];
  non_lues: number;
}

export function listerNotifications(): Promise<ListeNotifications> {
  return requete<ListeNotifications>("/notifications");
}

export function marquerLue(id: string): Promise<{ non_lues: number }> {
  return requete<{ non_lues: number }>(`/notifications/${id}/lue`, { method: "POST" });
}

export function toutMarquerLu(): Promise<{ non_lues: number }> {
  return requete<{ non_lues: number }>("/notifications/tout-lu", { method: "POST" });
}
