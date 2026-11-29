/**
 * Statuts et résultats d'appel des leads (« Statuts » et « Résultats d'appel »).
 *
 * UNE SEULE TABLE PAR NOTION : les libellés des statuts restent dans
 * `LIBELLES_STATUT_LEAD` (api-types), ici on ajoute ce que cette table ne
 * porte pas, le ton de la pastille et l'ordre d'affichage. Les règles de
 * chaque résultat (décroché, date et commentaire exigés, confirmation) sont
 * celles du serveur : le front les rejoue pour ne pas laisser partir un appel que
 * le serveur refuserait en 422.
 */
import { jourDeParis } from "@/lib/formats";
import {
  LIBELLES_STATUT_LEAD, type ResultatAppel, type StatutLead,
} from "@/lib/api-types";

export type TonStatut = "gray" | "amber" | "blue" | "green" | "red";

export const STATUTS_LEAD: { code: StatutLead; libelle: string; ton: TonStatut }[] = [
  { code: "nouveau", libelle: LIBELLES_STATUT_LEAD.nouveau, ton: "gray" },
  { code: "injoignable", libelle: LIBELLES_STATUT_LEAD.injoignable, ton: "amber" },
  { code: "a_rappeler", libelle: LIBELLES_STATUT_LEAD.a_rappeler, ton: "blue" },
  { code: "rdv_pris", libelle: LIBELLES_STATUT_LEAD.rdv_pris, ton: "green" },
  { code: "pas_interesse", libelle: LIBELLES_STATUT_LEAD.pas_interesse, ton: "red" },
  { code: "hors_cible", libelle: LIBELLES_STATUT_LEAD.hors_cible, ton: "red" },
  { code: "opposition", libelle: LIBELLES_STATUT_LEAD.opposition, ton: "red" },
];

/** La classe COMPLÈTE de chaque ton, écrite en toutes lettres : Tailwind ne
 *  garde que les classes qu'il trouve entières dans les sources, et
 *  `statut-pastille-${ton}` les laissait purger (pastilles sans couleur). */
export const CLASSE_PASTILLE: Record<TonStatut, string> = {
  gray: "statut-pastille-gray",
  amber: "statut-pastille-amber",
  blue: "statut-pastille-blue",
  green: "statut-pastille-green",
  red: "statut-pastille-red",
};

export interface ResultatAppelDef {
  code: ResultatAppel;
  libelle: string;
  decroche: boolean;
  exigeDate: boolean;
  exigeCommentaire: boolean;
  /** Phrase de confirmation à lire avant d'enregistrer, nulle sinon. */
  confirmation: string | null;
}

/** Dans l'ordre du menu : les cinq « A décroché », puis les trois « N'a pas
 *  décroché ». */
export const RESULTATS_APPEL: ResultatAppelDef[] = [
  { code: "rdv", libelle: "RDV pris", decroche: true, exigeDate: true, exigeCommentaire: false, confirmation: null },
  { code: "a_relancer", libelle: "À relancer", decroche: true, exigeDate: true, exigeCommentaire: true, confirmation: null },
  { code: "pas_interesse", libelle: "Pas intéressé", decroche: true, exigeDate: false, exigeCommentaire: true, confirmation: null },
  {
    code: "hors_cible", libelle: "Hors cible", decroche: true, exigeDate: false, exigeCommentaire: false,
    confirmation: "Le lead sera exclu de la prospection. Confirmer ?",
  },
  {
    code: "opposition", libelle: "Opposition", decroche: true, exigeDate: false, exigeCommentaire: false,
    confirmation: "Le numéro sera bloqué définitivement. Confirmer ?",
  },
  { code: "pas_de_reponse", libelle: "Pas de réponse", decroche: false, exigeDate: false, exigeCommentaire: false, confirmation: null },
  { code: "messagerie", libelle: "Messagerie", decroche: false, exigeDate: false, exigeCommentaire: false, confirmation: null },
  { code: "faux_numero", libelle: "Faux numéro", decroche: false, exigeDate: false, exigeCommentaire: false, confirmation: null },
];

/** Un code inconnu (valeur ajoutée côté serveur) ne casse pas l'écran : le
 *  code brut sert de libellé. */
export function resultatAppel(code: ResultatAppel): ResultatAppelDef {
  return RESULTATS_APPEL.find((r) => r.code === code) ?? {
    code, libelle: String(code), decroche: false, exigeDate: false,
    exigeCommentaire: false, confirmation: null,
  };
}

const JOUR_MS = 86_400_000;

/**
 * La date prévue d'un formulaire d'appel : +2 jours pour un RDV, +7 pour une
 * relance, à 10h00 heure de Paris, au format d'un `datetime-local`
 * (« 2026-11-25T10:00 »). Vide pour les autres résultats.
 */
export function dateParDefaut(resultat: ResultatAppel, maintenant: Date = new Date()): string {
  const jours = resultat === "rdv" ? 2 : resultat === "a_relancer" ? 7 : null;
  if (jours === null) return "";
  return `${jourDeParis(new Date(maintenant.getTime() + jours * JOUR_MS))}T10:00`;
}

/** « aujourd'hui », « il y a 3 j », « il y a 2 mois » (colonne Dernière action). */
export function ilYa(valeur: string, maintenant: Date = new Date()): string {
  const jours = Math.floor((maintenant.getTime() - new Date(valeur).getTime()) / JOUR_MS);
  if (jours < 1) return "aujourd'hui";
  if (jours < 30) return `il y a ${jours} j`;
  return `il y a ${Math.floor(jours / 30)} mois`;
}

/* Le blocage s'écrit au format court des listes, `dateCourte`
   (« 19/12/2026 »), pas en « 19/12 » sans l'année. */
