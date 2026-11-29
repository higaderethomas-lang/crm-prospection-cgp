/**
 * L'ÂGE CALCULÉ (il sert à toute la suite du bilan). Il ne se stocke jamais : il se lit à côté de la date, et changer
 * de date le change. Une date illisible n'a pas d'âge plutôt qu'un âge faux.
 *
 * Une année seule reste lue (anciennes fiches, où les personnes rattachées
 * n'avaient que l'année) : l'âge est alors celui atteint dans l'année, et la
 * fiche demande de compléter la date.
 */
import { dateNaissanceIso } from "@/lib/date-locale";

export function ageDepuis(saisie: string | null | undefined, aujourdhui = new Date()): number | null {
  const valeur = (saisie ?? "").trim();
  if (valeur === "") return null;
  const courante = aujourdhui.getFullYear();
  if (/^\d{4}$/.test(valeur)) {
    const age = courante - Number(valeur);
    return age >= 0 && age <= 120 ? age : null;
  }
  const iso = dateNaissanceIso(valeur);
  if (!iso) return null;
  const [annee, mois, jour] = iso.split("-").map(Number);
  const anniversairePasse = aujourdhui.getMonth() + 1 > mois
    || (aujourdhui.getMonth() + 1 === mois && aujourdhui.getDate() >= jour);
  const age = courante - annee - (anniversairePasse ? 0 : 1);
  return age >= 0 && age <= 120 ? age : null;
}
