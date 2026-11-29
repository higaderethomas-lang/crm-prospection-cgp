/**
 * Helpers purs de l'écran Analytics CRM : traduction des
 * filtres temporels en bornes de période API, fenêtres comparatives du
 * graphique Performance, libellés des buckets.
 */
import { dateAxeGraphe, dateAxeSemaine } from "./formats";
import { isoDepuisDate } from "./date-locale";

import type { BucketProspection, Granularite, Periode } from "./api-types";

/** Plage du calendrier (forme minimale de DateRange de react-day-picker). */
export interface PlageDates {
  from?: Date;
  to?: Date;
}

const MOIS_COURTS = [
  "Janv.", "Fév.", "Mars", "Avr.", "Mai", "Juin",
  "Juil.", "Août", "Sept.", "Oct.", "Nov.", "Déc.",
];

/** "YYYY-MM-DD" en heure locale (jamais toISOString : décalage UTC). L'aide
 *  commune, pas une recopie. */
const isoLocal = isoDepuisDate;

function dernierJourDuMois(annee: number, mois: number): Date {
  return new Date(annee, mois + 1, 0);
}

/** Priorité maquette : plage personnalisée > mois > année > tout. */
export function construirePeriode(
  annee: string,
  mois: string,
  plage: PlageDates | undefined,
): Periode {
  if (plage?.from) {
    return { date_debut: isoLocal(plage.from), date_fin: isoLocal(plage.to ?? plage.from) };
  }
  if (annee !== "all") {
    const a = parseInt(annee);
    if (mois !== "all") {
      const m = parseInt(mois);
      return {
        date_debut: isoLocal(new Date(a, m, 1)),
        date_fin: isoLocal(dernierJourDuMois(a, m)),
      };
    }
    return { date_debut: `${a}-01-01`, date_fin: `${a}-12-31` };
  }
  return {};
}

/**
 * Plage par défaut du sélecteur segmenté : période calendaire réelle,
 * toujours ancrée sur aujourd'hui (le sélecteur ne navigue pas une
 * semaine/mois/année passée, c'est le rôle de la plage personnalisée).
 * Pas de fenêtre glissante (30 derniers jours, 12 dernières semaines, etc.),
 * qui ne parle pas au conseiller :
 * - jour : aujourd'hui, un seul jour ;
 * - semaine : du lundi de la semaine courante à aujourd'hui ;
 * - mois : du 1er du mois courant à aujourd'hui ;
 * - annee : du 1er janvier à aujourd'hui.
 */
export function plageSegment(segment: Granularite, maintenant: Date): Periode {
  const fin = isoLocal(maintenant);
  if (segment === "jour") {
    return { date_debut: fin, date_fin: fin };
  }
  if (segment === "semaine") {
    return { date_debut: isoLocal(lundiDeLaSemaine(maintenant)), date_fin: fin };
  }
  if (segment === "mois") {
    const debut = new Date(maintenant.getFullYear(), maintenant.getMonth(), 1);
    return { date_debut: isoLocal(debut), date_fin: fin };
  }
  return { date_debut: `${maintenant.getFullYear()}-01-01`, date_fin: fin };
}

/** La période de « CRM & prospection » : les
 *  quatre fenêtres d'Analytics, plus « Tout », sans borne, par défaut. Sans
 *  « Tout », la vue Mois cachait tout dossier ouvert avant le 1er, et la vue
 *  Année tout le pipe au 1er janvier. */
export type PeriodeCrm = Granularite | "tout";

export function plagePeriodeCrm(periode: PeriodeCrm, maintenant: Date): Periode {
  return periode === "tout" ? {} : plageSegment(periode, maintenant);
}

export const PERIODES_CRM: readonly PeriodeCrm[] = ["tout", "annee", "mois", "semaine", "jour"];

/** Lundi de la semaine du jour donné (semaines lundi-dimanche, comme la
 *  troncature `semaine` du back). */
function lundiDeLaSemaine(d: Date): Date {
  const lundi = new Date(d);
  lundi.setDate(lundi.getDate() - ((lundi.getDay() + 6) % 7));
  return lundi;
}

/** Granularité des graphiques, dérivée du filtre (comportement maquette). */
export function granulariteDerivee(
  annee: string,
  mois: string,
  plage: PlageDates | undefined,
): Granularite {
  if (plage?.from) return "jour";
  if (annee === "all") return "annee";
  return mois === "all" ? "mois" : "jour";
}

export interface Fenetre {
  label: string;
  debut: string;
  fin: string;
  /** Fin de la portion comparable à la période en cours (durée égale,
   *  `periodePrecedenteEgale`) : posée sur la seule fenêtre précédente du
   *  mode segmenté, lue par `deltaFenetres`. Le graphe garde `fin`. */
  finEgale?: string;
}

function fenetreMois(annee: number, mois: number): Fenetre {
  const d = new Date(annee, mois, 1);
  return {
    label: `${MOIS_COURTS[d.getMonth()]} ${String(d.getFullYear()).slice(2)}`,
    debut: isoLocal(d),
    fin: isoLocal(dernierJourDuMois(d.getFullYear(), d.getMonth())),
  };
}

/**
 * Les 3 fenêtres du graphique Performance : période précédente, sélectionnée,
 * suivante (comportement maquette : plage décalée de sa durée, sinon mois ±1).
 */
export function fenetresComparatives(
  annee: string,
  mois: string,
  plage: PlageDates | undefined,
  maintenant: Date,
): Fenetre[] {
  if (plage?.from) {
    const debut = new Date(plage.from);
    const fin = new Date(plage.to ?? plage.from);
    const jourMs = 24 * 3600 * 1000;
    const dureeJours = Math.round((fin.getTime() - debut.getTime()) / jourMs) + 1;
    const libelle = (d: Date) => dateAxeGraphe(d);
    return [-1, 0, 1].map(decalage => {
      const f = new Date(debut);
      f.setDate(f.getDate() + decalage * dureeJours);
      const t = new Date(fin);
      t.setDate(t.getDate() + decalage * dureeJours);
      return {
        label: dureeJours === 1 ? libelle(f) : `${libelle(f)} → ${libelle(t)}`,
        debut: isoLocal(f),
        fin: isoLocal(t),
      };
    });
  }
  // Filtre à la maille année ("Toute l'année" ou "Toutes années") : comparer
  // des années, pas retomber sur le mois courant (qui peut être hors filtre).
  if (mois === "all") {
    const anneeBase = annee !== "all" ? parseInt(annee) : maintenant.getFullYear();
    return [-1, 0, 1].map(decalage => {
      const a = anneeBase + decalage;
      return { label: String(a), debut: `${a}-01-01`, fin: `${a}-12-31` };
    });
  }
  const base =
    annee !== "all"
      ? { a: parseInt(annee), m: parseInt(mois) }
      : { a: maintenant.getFullYear(), m: maintenant.getMonth() };
  return [-1, 0, 1].map(decalage => fenetreMois(base.a, base.m + decalage));
}

/**
 * Les 3 fenêtres du graphique Performance en mode segmenté : les deux
 * périodes précédentes et la courante, à l'unité du segment (le pendant de
 * `fenetresComparatives` pour le sélecteur segmenté).
 *
 * L'AXE S'ARRÊTE À LA PÉRIODE COURANTE :
 * la fenêtre « suivante » du segment courant est future par construction,
 * et le graphe montrait « Nov. 26 », vide, en octobre. Le mode
 * Personnaliser garde précédente, choisie et suivante : une période passée
 * choisie a une suite qui existe.
 */
export function fenetresSegment(segment: Granularite, maintenant: Date): Fenetre[] {
  const fenetres: Fenetre[] = [-2, -1, 0].map(decalage => {
    if (segment === "jour") {
      const d = new Date(maintenant);
      d.setDate(d.getDate() + decalage);
      const iso = isoLocal(d);
      return { label: libelleBucket(iso, "jour"), debut: iso, fin: iso };
    }
    if (segment === "semaine") {
      const debut = lundiDeLaSemaine(maintenant);
      debut.setDate(debut.getDate() + decalage * 7);
      const fin = new Date(debut);
      fin.setDate(fin.getDate() + 6);
      return {
        label: libelleBucket(isoLocal(debut), "semaine"),
        debut: isoLocal(debut),
        fin: isoLocal(fin),
      };
    }
    if (segment === "mois") {
      return fenetreMois(maintenant.getFullYear(), maintenant.getMonth() + decalage);
    }
    const a = maintenant.getFullYear() + decalage;
    return { label: String(a), debut: `${a}-01-01`, fin: `${a}-12-31` };
  });
  // La précédente garde ses bornes pleines pour le graphe ; le delta des
  // cartes, lui, ne lit que sa portion à durée égale.
  fenetres[1].finEgale = periodePrecedenteEgale(segment, maintenant).date_fin;
  return fenetres;
}

/** Début de la période calendaire du segment qui contient `jour`. */
function debutDuSegment(segment: Granularite, jour: Date): Date {
  if (segment === "semaine") return lundiDeLaSemaine(jour);
  if (segment === "mois") return new Date(jour.getFullYear(), jour.getMonth(), 1);
  if (segment === "annee") return new Date(jour.getFullYear(), 0, 1);
  return new Date(jour.getFullYear(), jour.getMonth(), jour.getDate());
}

/**
 * La période précédente À DURÉE ÉGALE de la période en cours du segment :
 * elle commence au début de la période
 * d'avant et dure autant de jours que la période en cours, aujourd'hui
 * compris, sans déborder sur elle (le 31 mars se compare à février entier).
 *
 * Sans elle, le 7 novembre comparerait sept jours au mois d'octobre entier :
 * une activité parfaitement régulière s'afficherait « -77 % ».
 */
export function periodePrecedenteEgale(segment: Granularite, maintenant: Date): Periode {
  const jourMs = 24 * 3600 * 1000;
  const aujourdhui = new Date(maintenant.getFullYear(), maintenant.getMonth(), maintenant.getDate());
  const debut = debutDuSegment(segment, aujourdhui);
  const veilleDuDebut = new Date(debut);
  veilleDuDebut.setDate(veilleDuDebut.getDate() - 1);
  const debutPrecedent = debutDuSegment(segment, veilleDuDebut);
  // Jours écoulés, aujourd'hui compris (arrondi : un changement d'heure
  // fait une journée de 23 ou 25 heures).
  const duree = Math.round((aujourdhui.getTime() - debut.getTime()) / jourMs) + 1;
  const finPrecedente = new Date(debutPrecedent);
  finPrecedente.setDate(finPrecedente.getDate() + duree - 1);
  const fin = finPrecedente < veilleDuDebut ? finPrecedente : veilleDuDebut;
  return { date_debut: isoLocal(debutPrecedent), date_fin: isoLocal(fin) };
}

/**
 * Ramène la fin d'une plage à aujourd'hui quand elle est future : sans ce
 * plafond, `comblerPlage` sur "Toute l'année"
 * courante fabriquerait des buckets futurs à zéro et le delta comparerait
 * décembre (vide par construction) à novembre. Les bornes envoyées à
 * l'API ne changent pas : seul le comblement est plafonné.
 */
export function plafonnerAujourdhui(plage: Periode, maintenant: Date): Periode {
  const aujourdhui = isoLocal(maintenant);
  if (!plage.date_fin || plage.date_fin <= aujourdhui) return plage;
  return { ...plage, date_fin: aujourdhui };
}

/** Variation en % du précédent ; null quand le précédent est nul (pas de
 *  base de comparaison, jamais une division par zéro). */
export function variationPct(actuel: number, precedent: number): number | null {
  if (precedent === 0) return null;
  return ((actuel - precedent) / precedent) * 100;
}

export interface DeltaSerie {
  actuel: number;
  precedent: number;
  pct: number | null;
}

/** Delta des cartes d'indicateurs (mode Personnaliser) : dernier bucket vs précédent
 *  d'une série comblée. Null sous deux points : rien à comparer. */
export function deltaSerie(valeurs: number[]): DeltaSerie | null {
  if (valeurs.length < 2) return null;
  const actuel = valeurs[valeurs.length - 1];
  const precedent = valeurs[valeurs.length - 2];
  return { actuel, precedent, pct: variationPct(actuel, precedent) };
}

/**
 * Delta des cartes d'indicateurs en mode segmenté : la série de la
 * plage courante ne compte qu'un bucket par construction (plage = période
 * courante à la granularité du segment), `deltaSerie` y serait mort. On
 * compare la fenêtre courante (la dernière) à la précédente des
 * fenêtres comparatives déjà chargées pour le graphe Performance
 * (`agregerFenetres`) : le libellé « vs mois précédent » dit vrai.
 *
 * À DURÉE ÉGALE : la précédente ne compte que sa portion comparable
 * (`egale`, cf. `periodePrecedenteEgale`), sinon le mois en cours partiel
 * se comparerait au mois précédent entier.
 */
export function deltaFenetres(
  lignes: LigneFenetre[],
  champ: "leads" | "appeles" | "decroches" | "rdv_pris",
): DeltaSerie | null {
  if (lignes.length < 2) return null;
  const ligne = lignes[lignes.length - 2];
  const precedent = (ligne.egale ?? ligne)[champ];
  const actuel = lignes[lignes.length - 1][champ];
  return { actuel, precedent, pct: variationPct(actuel, precedent) };
}

/** Granularité de la mini-série des cartes d'indicateurs en mode segmenté : un cran
 *  plus fine que le segment, sinon la plage courante tient dans un seul
 *  bucket et la sparkline est morte par construction. */
export function granulariteMiniSerie(segment: Granularite): Granularite {
  return segment === "annee" ? "mois" : "jour";
}

/**
 * Comble une série sur TOUTE la plage demandée, bornes comprises : les deux
 * bouts vides comptent (une série vide devient une suite de zéros), là où
 * `comblerBuckets` ne comble qu'entre premier et dernier bucket observés.
 * Nécessaire aux deltas et sparklines des cartes d'indicateurs : le dernier bucket
 * doit être la période courante même sans donnée. `date_debut` doit être
 * aligné sur un début de bucket (c'est le cas de toutes les plages
 * produites par `plageSegment` et `construirePeriode`) ; plage sans bornes
 * ("Toutes années") : retombe sur `comblerBuckets`, qui comble les trous
 * entre buckets observés sans inventer de bornes.
 */
export function comblerPlage<T extends { periode: string }>(
  buckets: T[],
  granularite: Granularite,
  vide: Omit<T, "periode">,
  plage: Periode,
): T[] {
  if (!plage.date_debut || !plage.date_fin) {
    return comblerBuckets(buckets, granularite, vide);
  }
  const parPeriode = new Map(buckets.map(b => [b.periode, b]));
  const [a, m, j] = plage.date_debut.split("-").map(Number);
  const curseur = new Date(a, m - 1, j);
  const resultat: T[] = [];
  // Même garde-fou que comblerBuckets : ~10 ans au jour.
  for (let i = 0; i < 4000; i++) {
    const iso = isoLocal(curseur);
    if (iso > plage.date_fin) break;
    resultat.push(parPeriode.get(iso) ?? ({ ...vide, periode: iso } as T));
    if (granularite === "jour") curseur.setDate(curseur.getDate() + 1);
    else if (granularite === "semaine") curseur.setDate(curseur.getDate() + 7);
    else if (granularite === "mois") curseur.setMonth(curseur.getMonth() + 1);
    else curseur.setFullYear(curseur.getFullYear() + 1);
  }
  return resultat;
}

/**
 * Comble les trous d'une série de buckets (le back ne renvoie que
 * les buckets non vides) : sans ça, deux mois séparés par un mois vide
 * apparaissent adjacents et la tendance du graphique ment.
 */
export function comblerBuckets<T extends { periode: string }>(
  buckets: T[],
  granularite: Granularite,
  vide: Omit<T, "periode">,
): T[] {
  if (buckets.length < 2) return buckets;
  const parPeriode = new Map(buckets.map(b => [b.periode, b]));
  const fin = buckets[buckets.length - 1].periode;
  const [a, m, j] = buckets[0].periode.split("-").map(Number);
  const curseur = new Date(a, m - 1, j);
  const resultat: T[] = [];
  // Garde-fou : jamais plus de buckets qu'une dizaine d'années au jour.
  for (let i = 0; i < 4000; i++) {
    const iso = isoLocal(curseur);
    if (iso > fin) break;
    resultat.push(parPeriode.get(iso) ?? ({ ...vide, periode: iso } as T));
    if (granularite === "jour") curseur.setDate(curseur.getDate() + 1);
    else if (granularite === "semaine") curseur.setDate(curseur.getDate() + 7);
    else if (granularite === "mois") curseur.setMonth(curseur.getMonth() + 1);
    else curseur.setFullYear(curseur.getFullYear() + 1);
  }
  return resultat;
}

type Comptes = Pick<BucketProspection, "leads" | "appeles" | "decroches" | "rdv_pris">;

export type LigneFenetre = Fenetre & Comptes & {
  /** Les comptes de la seule portion à durée égale (`Fenetre.finEgale`). */
  egale?: Comptes;
};

/** Somme les buckets `jour` de chaque fenêtre (bornes incluses), et de sa
 *  portion à durée égale quand elle en a une.
 *
 *  Limite connue : en segment année, les buckets sont mensuels ; le mois où tombe
 *  `finEgale` compte en entier dans la portion égale. Plafond : au plus un
 *  mois de trop sur onze à douze. Évolution possible : buckets au jour pour cette
 *  fenêtre (AnalyticsCRM.tsx, `granulariteFenetres`). */
export function agregerFenetres(
  buckets: BucketProspection[],
  fenetres: Fenetre[],
): LigneFenetre[] {
  const sommer = (debut: string, fin: string): Comptes => {
    const dedans = buckets.filter(b => b.periode >= debut && b.periode <= fin);
    const somme = (champ: keyof Comptes) => dedans.reduce((acc, b) => acc + b[champ], 0);
    return {
      leads: somme("leads"),
      appeles: somme("appeles"),
      decroches: somme("decroches"),
      rdv_pris: somme("rdv_pris"),
    };
  };
  return fenetres.map(fenetre => ({
    ...fenetre,
    ...sommer(fenetre.debut, fenetre.fin),
    ...(fenetre.finEgale ? { egale: sommer(fenetre.debut, fenetre.finEgale) } : {}),
  }));
}

/** Libellé d'axe d'un bucket (`periode` = premier jour du bucket). */
export function libelleBucket(periodeIso: string, granularite: Granularite): string {
  const [a, m, j] = periodeIso.split("-").map(Number);
  const d = new Date(a, m - 1, j);
  if (granularite === "jour") return dateAxeGraphe(d);
  if (granularite === "semaine") return dateAxeSemaine(d);
  if (granularite === "mois") {
    return `${MOIS_COURTS[d.getMonth()]} ${String(d.getFullYear()).slice(2)}`;
  }
  return String(d.getFullYear());
}
