import { dateCourte } from "@/lib/formats";

/* Seuil d'AFFICHAGE de l'alerte d'échéance RC pro (tuile et tableau des
   cabinets), pas une règle métier : renouveler une police prend des
   semaines, prévenir au dernier jour ne sert à rien. Deux mois. */
const JOURS_ALERTE_RCP = 60;

export type EtatValidite = "ok" | "attention" | "a_faire";

/** L'état de la validité RC pro, dérivé de la seule date d'expiration. */
export function validiteRcp(dateExpiration: string | null, aujourdhui: Date): {
  etat: EtatValidite; detail: string;
} {
  if (!dateExpiration) {
    return { etat: "a_faire", detail: "Date d'expiration non renseignée." };
  }
  const expiration = new Date(`${dateExpiration}T00:00:00`);
  const jours = Math.ceil(
    (expiration.getTime() - aujourdhui.getTime()) / (24 * 3600 * 1000),
  );
  if (jours < 0) {
    return { etat: "a_faire", detail: `Expirée depuis le ${dateCourte(dateExpiration)}.` };
  }
  if (jours <= JOURS_ALERTE_RCP) {
    return { etat: "attention", detail: `Expire le ${dateCourte(dateExpiration)}.` };
  }
  return { etat: "ok", detail: `Valide jusqu'au ${dateCourte(dateExpiration)}.` };
}
