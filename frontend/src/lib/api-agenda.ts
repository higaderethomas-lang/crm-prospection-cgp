/**
 * Lecture des créneaux de l'agenda Google du conseiller.
 *
 * L'agenda s'affiche pendant qu'on sélectionne la date. Sert les modales de
 * rendez-vous, qui montrent les heures déjà prises.
 *
 * LA SEMAINE ET NON LE JOUR : on voit l'agenda de la semaine pour choisir
 * le jour et l'heure du rendez-vous client. La lecture prend une PLAGE et
 * rend ses jours groupés, tous
 * présents même libres. Un seul appel Google la couvre entière.
 *
 * LA ROUTE NE REFUSE JAMAIS : sans boîte connectée, sans configuration
 * Google ou sur une panne, elle rend `disponible: false` avec un motif, en
 * 200. Voir son agenda est un confort ; saisir sa date reste le geste, et un
 * appelant n'a donc aucune erreur à rattraper. (Une plage invalide, elle,
 * est un 400 : c'est une faute d'appelant, pas un incident d'agenda.)
 */
import { requete } from "@/lib/api-core";

/** Une heure déjà prise. Les deux bornes sont nulles pour un événement
 *  d'une journée entière : lui inventer 00:00-00:00 dirait au conseiller
 *  qu'il est libre l'après-midi. Une fin à `24:00` dit un rendez-vous qui
 *  déborde sur le lendemain, dont la suite se lit sur la colonne suivante. */
export interface CreneauAgenda {
  debut: string | null;
  fin: string | null;
  /** L'intitulé du rendez-vous, nul quand
   *  l'événement n'a pas de titre chez Google : on n'en fabrique pas. */
  intitule: string | null;
  /** `google` (agenda du conseiller) ou `crm` (rendez-vous du pipe) : un
   *  rendez-vous du CRM non poussé dans Google ne disparaît pas de la
   *  semaine. */
  source?: "google" | "crm";
}

/** Un jour de la plage. Présent même libre : un jour absent et un jour
 *  libre ne se distinguent pas à l'écran. */
export interface JourAgenda {
  /** ISO `YYYY-MM-DD`. */
  jour: string;
  creneaux: CreneauAgenda[];
}

/** `disponible` à faux : la grille ne s'affiche pas. Motifs connus :
 *  `boite_non_connectee`, `google_non_configure`, `scope_manquant` (le
 *  conseiller a branché sa boîte avant l'ajout de l'agenda, il la reconnecte
 *  une fois) et `echec`. */
export interface CreneauxDeLaPlage {
  disponible: boolean;
  motif: string | null;
  jours: JourAgenda[];
}

/** `du` et `au` au format ISO (YYYY-MM-DD), bornes INCLUSES. Un jour seul se
 *  demande avec les deux égaux ; la plage est plafonnée à 31 jours côté
 *  serveur. */
export function lireCreneaux(
  du: string,
  au: string,
  /** Le conseiller pour qui l'on planifie :
   *  l'assistante lit les rendez-vous du pipe de la conseillère, pas sa
   *  propre grille vide. Absent : l'agenda de l'utilisateur connecté. */
  conseillerId?: string | null,
): Promise<CreneauxDeLaPlage> {
  const pour = conseillerId ? `&conseiller_id=${encodeURIComponent(conseillerId)}` : "";
  return requete<CreneauxDeLaPlage>(
    `/agenda/creneaux?du=${encodeURIComponent(du)}&au=${encodeURIComponent(au)}${pour}`,
  );
}
