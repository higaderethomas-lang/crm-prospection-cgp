/**
 * LE RENDEMENT D'UN SUPPORT, CALCULÉ : le rendement annualisé qui relie le
 * versement initial, la valorisation à date, les versements programmés et la
 * date d'ouverture. L'outil le PROPOSE en grisé ; une valeur saisie à la main prime toujours.
 *
 * UN TAUX DE RENDEMENT INTERNE. Les flux :
 * - le versement initial (clé `totalVersements`, libellé « Versement initial »),
 *   à la date d'ouverture ; à 0, seuls les mensuels comptent (un champ vide
 *   rend la saisie incomplète, `saisieRendementComplete`) ;
 * - chaque versement mensuel, le même jour de chaque mois suivant (le dernier
 *   jour du mois pour un 31 en février), jusqu'au jour inclus ;
 * - la valorisation à date.
 * On cherche r tel que la somme des flux capitalisés au jour, au taux r sur
 * leur durée en années (jours / 365,25), égale la valorisation ; dichotomie :
 * cette somme croît avec r. Des versements réguliers engagent plus de capital
 * pour la même valorisation : ils font BAISSER le rendement. Contrôle : 50 000
 * devenus 58 000 en 6 ans sans versement font 2,5 % par an.
 *
 * LES VERSEMENTS COMPLÉMENTAIRES : facultatifs,
 * montant et date, plusieurs lignes ; chacun entre dans le TRI à SA date. Sans
 * eux, un versement ponctuel est ignoré et le rendement affiché est trop élevé.
 * Une ligne sans montant ou sans date lisible, ou datée après le jour, est
 * ignorée ; datée avant l'ouverture, elle se pose à l'ouverture.
 *
 * Pas de proposition sous trois mois d'ancienneté (un rendement annualisé sur
 * quelques semaines n'a pas de sens) ni sur une saisie incomplète.
 */
export type EntreesRendement = {
  totalVersements: number;
  valeur: number;
  versementMensuel: number;
  /** Les versements libres, date JJ/MM/AAAA ou ISO. */
  versementsComplementaires?: { montant: number; date: string }[];
  /** JJ/MM/AAAA ou ISO. */
  dateOuverture: string;
  /** Le jour de référence (injecté pour les tests). */
  aujourdhui: Date;
};

const MS_PAR_MOIS = 30.4375 * 86_400_000;
const MS_PAR_AN = 365.25 * 86_400_000;

function lireDate(texte: string | undefined): Date | undefined {
  const t = (texte ?? "").trim();
  const fr = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(t);
  const iso = /^(\d{4})-(\d{2})-(\d{2})/.exec(t);
  const [a, m, j] = fr ? [fr[3], fr[2], fr[1]] : iso ? [iso[1], iso[2], iso[3]] : [];
  if (!a) return undefined;
  const d = new Date(Date.UTC(Number(a), Number(m) - 1, Number(j)));
  return d.getUTCFullYear() === Number(a) && d.getUTCMonth() === Number(m) - 1 && d.getUTCDate() === Number(j)
    ? d : undefined;
}

/** Le même jour `k` mois après `debut`, ramené au dernier jour d'un mois court. */
function moisPlus(debut: Date, k: number): Date {
  const annee = debut.getUTCFullYear();
  const mois = debut.getUTCMonth() + k;
  const dernier = new Date(Date.UTC(annee, mois + 1, 0)).getUTCDate();
  return new Date(Date.UTC(annee, mois, Math.min(debut.getUTCDate(), dernier)));
}

/** Les flux versés : montant et durée (années) jusqu'au jour. */
type Flux = { montant: number; annees: number };

function valeurCapitalisee(r: number, flux: Flux[]): number {
  return flux.reduce((total, f) => total + f.montant * (1 + r) ** f.annees, 0);
}

/** Le rendement annualisé en %, arrondi au dixième, ou `undefined`. */
export function rendementAnnualise(e: EntreesRendement): number | undefined {
  const debut = lireDate(e.dateOuverture);
  if (!debut || e.valeur <= 0) return undefined;
  const jour = e.aujourdhui.getTime();
  if ((jour - debut.getTime()) / MS_PAR_MOIS < 3) return undefined;
  const annees = (date: number) => (jour - date) / MS_PAR_AN;
  const flux: Flux[] = e.totalVersements > 0
    ? [{ montant: e.totalVersements, annees: annees(debut.getTime()) }] : [];
  if (e.versementMensuel > 0) {
    for (let k = 1; ; k += 1) {
      const date = moisPlus(debut, k).getTime();
      if (date > jour) break;
      flux.push({ montant: e.versementMensuel, annees: annees(date) });
    }
  }
  for (const v of e.versementsComplementaires ?? []) {
    const date = lireDate(v.date)?.getTime();
    if (!(v.montant > 0) || date === undefined || date > jour) continue;
    flux.push({ montant: v.montant, annees: annees(Math.max(date, debut.getTime())) });
  }
  // Sans aucun versement daté, rien à relier à la valorisation.
  if (flux.length === 0) return undefined;
  let bas = -0.99;
  let haut = 5;
  if (valeurCapitalisee(bas, flux) > e.valeur || valeurCapitalisee(haut, flux) < e.valeur) {
    return undefined;
  }
  for (let tour = 0; tour < 100; tour += 1) {
    const milieu = (bas + haut) / 2;
    if (valeurCapitalisee(milieu, flux) < e.valeur) bas = milieu; else haut = milieu;
  }
  return Math.round(((bas + haut) / 2) * 1000) / 10;
}

/** Ce qu'une ligne de placement porte pour son rendement (`LignePlacement`). */
export type LigneRendement = {
  encours: string; dateOuverture?: string; totalVersements?: string; versementMensuel?: string;
  /** La case « Versements réguliers » ; cochée, le montant mensuel est attendu. */
  versementsReguliers?: string;
  versementsComplementaires?: { montant: string; date: string }[];
};

/** LA SAISIE COMPLÈTE : le rendement ne se
 *  calcule qu'avec la date d'ouverture lisible, le versement initial saisi
 *  (« 0 » compte : un contrat alimenté seulement au mois), les
 *  versements programmés répondus (Oui + montant, ou Non), et la valorisation à
 *  date. Un versement complémentaire à moitié saisi (montant sans date
 *  lisible, ou l'inverse) rend la saisie incomplète ; une ligne vide ne
 *  compte pas. Avant : aucune valeur, même provisoire (-26,7 % pendant la
 *  frappe de la valorisation, 80,6 % sur un PER avant ses mensuels). */
export function saisieRendementComplete(
  ligne: LigneRendement, enNombre: (montant: string) => number,
): boolean {
  const saisi = (texte: string | undefined) => (texte ?? "").trim() !== "";
  if (!lireDate(ligne.dateOuverture) || !saisi(ligne.totalVersements) || !(enNombre(ligne.encours) > 0)) return false;
  /* Versements programmés : une RÉPONSE est attendue (Oui + montant, ou Non).
     Une question laissée sans réponse ne vaut pas
     « Non » (le PER à 80,6 % avant la saisie des mensuels). Une ligne
     d'avant les boutons Oui / Non qui porte un montant mensuel vaut « Oui ». */
  const mensuel = enNombre(ligne.versementMensuel ?? "") > 0;
  if (ligne.versementsReguliers === "oui" && !mensuel) return false;
  if (ligne.versementsReguliers !== "oui" && ligne.versementsReguliers !== "non" && !mensuel) return false;
  return (ligne.versementsComplementaires ?? []).every((v) => (
    saisi(v.montant) || saisi(v.date) ? saisi(v.montant) && lireDate(v.date) !== undefined : true
  ));
}

/** Le rendement calculé d'une ligne de placement, tel que l'écran le
 *  propose : rien tant que la saisie est incomplète. */
export function rendementDeLaLigne(
  ligne: LigneRendement, enNombre: (montant: string) => number, aujourdhui: Date,
): number | undefined {
  if (!saisieRendementComplete(ligne, enNombre)) return undefined;
  return rendementAnnualise({
    totalVersements: enNombre(ligne.totalVersements ?? ""), valeur: enNombre(ligne.encours),
    versementMensuel: enNombre(ligne.versementMensuel ?? ""),
    versementsComplementaires: (ligne.versementsComplementaires ?? []).map((v) => ({ montant: enNombre(v.montant), date: v.date })),
    dateOuverture: ligne.dateOuverture ?? "", aujourdhui,
  });
}

/** Le rendement CONNU d'une ligne : la saisie du CGP prime, sinon le calcul ;
 *  `null` quand ni l'un ni l'autre n'existe. */
export function rendementConnu(
  ligne: LigneRendement & { rendement?: string }, enNombre: (montant: string) => number, aujourdhui: Date,
): number | null {
  if ((ligne.rendement ?? "").trim() !== "") {
    const saisi = Number(ligne.rendement!.replace(/[\s%]/g, "").replace(",", "."));
    return Number.isFinite(saisi) ? saisi : null;
  }
  return rendementDeLaLigne(ligne, enNombre, aujourdhui) ?? null;
}
