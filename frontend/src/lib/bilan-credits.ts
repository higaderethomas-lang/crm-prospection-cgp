/**
 * Les crédits du foyer, côté écran (bloc Crédits).
 *
 * Un capital restant dû et une mensualité seuls permettent d'afficher une
 * ligne, pas de calculer un endettement ni de raisonner sur un rachat.
 *
 * LE CGP SAISIT CE QU'IL A, L'OUTIL CALCULE LE RESTE : avec capital, taux,
 * date de début et durée, la mensualité et le capital restant dû se
 * déduisent. Rien d'autre ne se déduit, un champ vide
 * reste vide ; mensualité et capital restant dû restent saisissables.
 *
 * Mêmes formules qu'au serveur (`services/bilan_credits.py`), verrouillées
 * par le même corpus `tools/cas_reference_bilan.json`.
 */
import { montantEnNombre } from "@/lib/formats";
import { estRenseigne, type ParametresBilan, type TitulaireRevenu } from "@/lib/bilan-revenus";

export const ECHEANCES_PAR_AN: Record<string, number> = {
  mensuelle: 12, trimestrielle: 4, annuelle: 1,
};

/** Les types qui EXIGENT un bien financé : un crédit immobilier sans bien
 *  laisse un passif en face de rien, et l'actif net ment. */
const TYPES_IMMOBILIERS = ["immo_rp", "immo_rs", "immo_locatif", "relais"];

/** Les types qui disent d'eux-mêmes qu'un crédit n'est pas immobilier, même
 *  rattaché à un bien (des travaux sur la maison restent des travaux). */
const TYPES_NON_IMMOBILIERS = ["consommation", "auto", "travaux", "pret_etudiant", "professionnel"];

/** Un crédit immobilier : d'un type immobilier, ou rattaché à un bien sans
 *  type qui dise le contraire (sinon un crédit travaux rattaché à la maison
 *  deviendrait « Prêt résidence principale · Maison » et perdrait son libellé
 *  libre). Jumelle de `bilan_credits.est_credit_immobilier`. */
export const estCreditImmobilier = (credit: Pick<Credit, "bien_id" | "type">): boolean =>
  TYPES_IMMOBILIERS.includes(credit.type)
  || (Boolean(credit.bien_id) && !TYPES_NON_IMMOBILIERS.includes(credit.type));

/** Le type de crédit qu'appelle un bien : c'est lui qui décide ensuite
 *  qu'un bien financé est obligatoire. « autre » hors des biens
 *  immobiliers connus. */
export function typeDeCreditDuBien(typeBien: string | undefined): string {
  if (typeBien === "Résidence principale") return "immo_rp";
  if (typeBien === "Résidence secondaire") return "immo_rs";
  if (typeBien === "Investissement locatif" || typeBien === "SCPI") return "immo_locatif";
  return "autre";
}

/** Le prêt qu'ouvre la section Crédit du bien `rang` : le premier crédit
 *  immobilier qui lui est rattaché, jamais des travaux. */
export const creditImmobilierDuBien = <C extends Pick<Credit, "bien_id" | "type">>(
  credits: C[], rang: number,
): C | undefined => credits.find((c) => c.bien_id === `bien:${rang}` && estCreditImmobilier(c));

/* Le libellé d'un crédit immobilier se génère
   selon le bien, il ne se saisit plus. Le type du BIEN décide (il peut changer
   après la création du crédit), le type du crédit à défaut ; un relais reste
   un relais. Jumelle de `bilan_credits.libelle_du_credit`. */
const PRET_PAR_TYPE_DE_BIEN: Record<string, string> = {
  "Résidence principale": "Prêt résidence principale",
  "Résidence secondaire": "Prêt résidence secondaire",
  "Investissement locatif": "Prêt investissement locatif",
  SCPI: "Prêt investissement locatif",
};
const PRET_PAR_TYPE_DE_CREDIT: Record<string, string> = {
  immo_rp: "Prêt résidence principale",
  immo_rs: "Prêt résidence secondaire",
  immo_locatif: "Prêt investissement locatif",
  relais: "Prêt relais",
};

/** Le nom d'un crédit, partout où il s'affiche : généré pour l'immobilier
 *  (« Prêt résidence principale · Maison », « PTZ · Maison »), le libellé libre sinon, à
 *  défaut le libellé de son type, à défaut « Crédit ». Le libellé stocké d'un
 *  crédit immobilier reste en base, il n'est plus lu. */
export function libelleDuCredit(
  credit: Credit,
  bien?: { type?: string; description?: string },
  types: { code: string; libelle: string }[] = [],
): string {
  if (!estCreditImmobilier(credit)) {
    return credit.libelle?.trim() || types.find((t) => t.code === credit.type)?.libelle || "Crédit";
  }
  /* Un PTZ s'appelle « PTZ · nom du bien », pour
     le distinguer du prêt principal du même bien. */
  const pret = credit.type === "relais"
    ? "Prêt relais"
    : credit.nature === "ptz"
      ? "PTZ"
      : PRET_PAR_TYPE_DE_BIEN[bien?.type ?? ""] ?? PRET_PAR_TYPE_DE_CREDIT[credit.type] ?? "Prêt immobilier";
  const nom = bien?.description?.trim();
  return nom ? `${pret} · ${nom}` : pret;
}

/** La nature qui départage deux prêts du même bien (« (PTZ) »). */
const NATURE_EN_SUFFIXE: Record<string, string> = {
  in_fine: "in fine", ptz: "PTZ", relais: "relais",
  differe_partiel: "différé partiel", differe_total: "différé total",
};

/** Le nom de chaque crédit de la liste, par identifiant. Deux crédits
 *  immobiliers au même libellé généré (prêt principal et PTZ d'un même bien,
 *  deux tranches, ou deux biens de même type et de même nom) portaient
 *  le même libellé : la nature les départage (« (PTZ) »), à défaut un
 *  numéro dans l'ordre de la liste (« (2) »). Un libellé libre ne change
 *  jamais : c'est le CGP qui l'a écrit. Jumelle de
 *  `bilan_credits.libelles_des_credits`. */
export function libellesDesCredits(
  credits: Credit[],
  bienDe: (credit: Credit) => { type?: string; description?: string } | undefined,
  types: { code: string; libelle: string }[] = [],
): Record<string, string> {
  const noms = credits.map((c) => libelleDuCredit(c, bienDe(c), types));
  const doublons = (liste: string[], rang: number) =>
    estCreditImmobilier(credits[rang])
    && liste.filter((n, k) => n === liste[rang] && estCreditImmobilier(credits[k])).length > 1;
  const parNature = noms.map((nom, rang) => {
    const suffixe = NATURE_EN_SUFFIXE[credits[rang].nature ?? ""];
    // « Prêt relais · X » ne prend pas « (relais) » : le nom le dit déjà.
    const utile = suffixe && !nom.toLowerCase().includes(suffixe.toLowerCase());
    return utile && doublons(noms, rang) ? `${nom} (${suffixe})` : nom;
  });
  const vus = new Map<string, number>();
  const resultat: Record<string, string> = {};
  parNature.forEach((nom, rang) => {
    if (!doublons(parNature, rang)) {
      resultat[credits[rang].id] = nom;
      return;
    }
    const numero = (vus.get(nom) ?? 0) + 1;
    vus.set(nom, numero);
    resultat[credits[rang].id] = `${nom} (${numero})`;
  });
  return resultat;
}

/** La liste des crédits après l'enregistrement d'une fenêtre : seuls les
 *  champs modifiés dans la fenêtre (`avant` -> `apres`) s'appliquent, sur le
 *  crédit COURANT de la liste. Recopier la ligne entière effaçait ce qui avait
 *  changé pendant que la fenêtre était ouverte (rebase de la fiche, autre
 *  onglet). `avant` nul : le brouillon d'un neuf, qui s'ajoute. Un crédit
 *  supprimé ailleurs pendant l'édition ne revient pas. */
export function enregistrerCredit(credits: Credit[], avant: Credit | null, apres: Credit): Credit[] {
  if (avant === null) return [...credits, apres];
  const cles = new Set([...Object.keys(avant), ...Object.keys(apres)]) as Set<keyof Credit>;
  const modifs: Partial<Credit> = {};
  for (const cle of cles) {
    if (avant[cle] !== apres[cle]) (modifs as Record<string, unknown>)[cle] = apres[cle];
  }
  return credits.map((c) => (c.id === apres.id ? { ...c, ...modifs } : c));
}

/** Le brouillon du crédit d'un bien qui porte encore un `creditRestant`
 *  d'avant : le capital restant dû en est repris, sinon la fenêtre s'ouvrait
 *  vide et l'enregistrement effaçait ce montant. Un « 0 » d'avant ne vaut pas
 *  un capital saisi (même règle que le rattachement depuis le bloc). */
export function repriseDuCreditRestant(brouillon: Credit, creditRestant: string | undefined): Credit {
  return montantEnNombre(creditRestant) > 0 && !estRenseigne(brouillon.capital_restant_du)
    ? { ...brouillon, capital_restant_du: creditRestant }
    : brouillon;
}

interface AssuranceCredit {
  presente?: boolean;
  taux_pct?: string;
  prime_mensuelle?: string;
  quotite_personne1?: string;
  quotite_personne2?: string;
  garanties?: string[];
  delegation?: boolean;
}

export interface Credit {
  id: string;
  type: string;
  libelle?: string;
  preteur?: string;
  /** Note libre, distincte du libellé (nom court affiché en tête de
   *  carte) : contexte, historique, ce qu'il faut savoir sur ce crédit. */
  commentaire?: string;
  titulaire: TitulaireRevenu | "indivision";
  /** L'actif financé, quand il y en a un. Obligatoire pour l'immobilier. */
  bien_id?: string | null;
  capital_initial?: string;
  date_deblocage?: string;
  duree_mois?: string;
  taux_nominal_pct?: string;
  type_taux?: string;
  nature?: string;
  differe_mois?: string;
  periodicite?: string;
  capital_restant_du?: string;
  date_valorisation?: string;
  duree_restante_mois?: string;
  date_fin?: string;
  mensualite?: string;
  assurance?: AssuranceCredit;
  garantie?: string;
  interets_deductibles?: boolean;
  /** « bien » : créé depuis la fenêtre du bien, il le suit ; « historique » :
   *  projeté d'une fiche d'avant le bloc. */
  origine?: string;
}

/** Un prêt où rien n'est saisi : la case « Crédit en cours » cochée, puis
 *  laissée telle quelle. Il part à la fermeture de la fenêtre du bien.
 *  Le type de prêt seul n'est pas une saisie, ni le
 *  taux à 0 % que le PTZ pose de lui-même ; un « PTZ » sans rien d'autre
 *  passait la garde et se lisait « PTZ · - · - » dans Charges. */
export function pretVierge(credit: Credit): boolean {
  const tauxPose = credit.nature === "ptz" && estRenseigne(credit.taux_nominal_pct)
    && montantEnNombre(credit.taux_nominal_pct) === 0;
  return [
    credit.preteur, credit.capital_initial, credit.date_deblocage, credit.duree_mois,
    tauxPose ? "" : credit.taux_nominal_pct, credit.mensualite, credit.capital_restant_du,
  ].every((v) => !estRenseigne(v));
}

export function tauxDePeriode(tauxAnnuelPct: number, periodicite: string): number {
  return tauxAnnuelPct / 100 / (ECHEANCES_PAR_AN[periodicite] ?? 12);
}

/** Annuité constante : M = K x i / (1 - (1+i)^-n).
 *  Taux nul : le capital se rembourse en parts égales (prêt à taux zéro,
 *  prêt familial), où la formule générale diviserait par zéro. */
export function mensualiteAmortissable(
  capital: number, tauxPeriode: number, echeances: number,
): number {
  if (capital <= 0 || echeances <= 0) return 0;
  if (tauxPeriode === 0) return capital / echeances;
  return (capital * tauxPeriode) / (1 - (1 + tauxPeriode) ** -echeances);
}

/** CRD(p) = K x ((1+i)^n - (1+i)^p) / ((1+i)^n - 1). */
export function capitalRestantDu(
  capital: number, tauxPeriode: number, echeances: number, payees: number,
): number {
  if (capital <= 0 || echeances <= 0) return Math.max(capital, 0);
  const p = Math.max(0, Math.min(payees, echeances));
  if (tauxPeriode === 0) return capital * (1 - p / echeances);
  const fn = (1 + tauxPeriode) ** echeances;
  const fp = (1 + tauxPeriode) ** p;
  return (capital * (fn - fp)) / (fn - 1);
}

/* --- Le capital saisi vieillit depuis sa date ----------------------------
 *
 * Jumelle de `bilan_credits._derouler`, appliquée partout. Le capital
 * saisi est celui du relevé, à la date du relevé :
 * lu il y a un an, il gonflait le passif de tout le capital remboursé depuis.
 * Les échéances tombent au jour anniversaire de la date du relevé. */

type JourIso = { annee: number; mois: number; jour: number };

/** Une date ISO lue sans fuseau (`new Date("2026-01-01")` est minuit UTC,
 *  la veille ailleurs qu'à l'est de Greenwich). */
function jourIso(texte: string | null | undefined): JourIso | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(texte ?? "");
  if (!m) return null;
  const [annee, mois, jour] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const verif = new Date(annee, mois - 1, jour);
  if (verif.getMonth() !== mois - 1 || verif.getDate() !== jour) return null;
  return { annee, mois, jour };
}

function jourDe(au: Date): JourIso {
  return { annee: au.getFullYear(), mois: au.getMonth() + 1, jour: au.getDate() };
}

function texteIso(j: JourIso): string {
  return `${j.annee}-${String(j.mois).padStart(2, "0")}-${String(j.jour).padStart(2, "0")}`;
}

/** Mois ENTIERS de `debut` à `fin` : l'anniversaire d'un 31 tombe le dernier
 *  jour d'un mois plus court (du 31/12 au 30/09, neuf mois). */
function moisEntre(debut: JourIso, fin: JourIso): number {
  let mois = (fin.annee - debut.annee) * 12 + (fin.mois - debut.mois);
  const dernierJour = new Date(fin.annee, fin.mois, 0).getDate();
  if (fin.jour < debut.jour && fin.jour !== dernierJour) mois -= 1;
  return mois;
}

function echeancesEntre(debut: JourIso, fin: JourIso, parAn: number): number {
  if (texteIso(fin) <= texteIso(debut)) return 0;
  return Math.floor(moisEntre(debut, fin) / (12 / parAn));
}

/** `j` décalé de `mois` mois, borné au dernier jour du mois atteint. */
function plusMois(j: JourIso, mois: number): JourIso {
  const rang = j.mois - 1 + mois;
  const annee = j.annee + Math.floor(rang / 12);
  const numero = (((rang % 12) + 12) % 12) + 1;
  return { annee, mois: numero, jour: Math.min(j.jour, new Date(annee, numero, 0).getDate()) };
}

/** Une échéance qui ne couvre pas l'intérêt ne fait ni baisser ni monter le
 *  capital : la fiche ne dit rien d'un amortissement négatif. */
function derouler(capital: number, tauxPeriode: number, echeance: number, nombre: number): number {
  let reste = capital;
  for (let k = 0; k < nombre; k += 1) {
    if (reste <= 0.005) break;
    const amorti = echeance - reste * tauxPeriode;
    if (amorti <= 0) continue;
    reste = Math.max(0, reste - amorti);
  }
  return reste;
}

function moisEcoules(debut: string | undefined, au: Date): number | null {
  /* ISO strict, comme le serveur (`_mois_ecoules`) : « 2025-1-1 » s'y lit à
     l'écran et pas au bilan imprimé. */
  const depart = jourIso(debut);
  if (depart === null) return null;
  let mois = (au.getFullYear() - depart.annee) * 12 + (au.getMonth() + 1 - depart.mois);
  if (au.getDate() < depart.jour) mois -= 1;
  return Math.max(mois, 0);
}

export interface DetailCredit {
  credit: Credit;
  mensualite: number;
  mensualiteCalculee: number;
  mensualiteForcee: boolean;
  mensualiteAssurance: number;
  mensualiteAvecAssurance: number;
  /** L'échéance ramenée au mois : c'est elle qu'on additionne. */
  mensualiteEquivalente: number;
  mensualiteAvecAssuranceEquivalente: number;
  echeancesParAn: number;
  capitalRestantDu: number;
  capitalRestantDuCalcule: number | null;
  /** Le capital saisi a été déroulé jusqu'au jour du calcul. */
  capitalRestantDuRecalcule: boolean;
  /** L'échéance ne couvre pas les intérêts de la période : signalé. */
  echeanceSousInterets: boolean;
  ecartCrdPct: number | null;
  ecartCrdSignale: boolean;
  dureeRestanteMois: number | null;
  dateFin: string | null;
  /** Date de fin passée : la ligne reste, ses échéances ne comptent plus. */
  termine: boolean;
  /** Pas encore débloqué au jour du calcul ; même effet que terminé. */
  aVenir: boolean;
  /** Pendant un différé (mensualité non saisie) : l'échéance d'après, ramenée au
   *  mois assurance comprise, et la date où elle commence ; `null` sinon. */
  apresDiffere: { mensualiteAvecAssuranceEquivalente: number; aPartirDu: string } | null;
  /** Intérêts seuls, sur toute la durée du prêt. Le nom prêtait à confusion
   *  (un "coût total" incluant l'assurance) : `coutTotalCredit` ci-dessous
   *  le complète, sans rien y changer. */
  coutTotal: number | null;
  /** Primes d'assurance sur toute la durée. Zéro n'est pas une absence :
   *  sans assurance mais avec une durée connue, elle vaut zéro. */
  assuranceTotale: number | null;
  /** Intérêts + assurance sur toute la durée. */
  coutTotalCredit: number | null;
  /** Capital + coût total : ce que le crédit aura vraiment coûté. */
  montantTotalRembourse: number | null;
  reconstituable: boolean;
  champsManquants: string[];
}

/** Un taux SAISI qui se lit : « Euribor+1 » (lu 0) n'en est pas un, « 0 » en
 *  est un (prêt à taux zéro). Jumelle de `bilan_credits._nombre_saisi`.
 *  Un taux stocké en NOMBRE (import, script) se lit aussi ;
 *  `0` faisait planter la fiche (`.trim` d'un nombre). */
function tauxLisible(texte: string | number | undefined): boolean {
  return montantEnNombre(texte as string | undefined) !== 0
    || /^[-+]?[0\s.,]*0[0\s.,]*%?$/.test(String(texte ?? "").trim());
}

/** Capital emprunté, date de début et durée (non nulle) SAISIS. Jumelle de
 *  `bilan_credits._capital_debut_et_duree_saisis`. */
function capitalDebutEtDureeSaisis(
  credit: Pick<Credit, "capital_initial" | "date_deblocage" | "duree_mois">,
): boolean {
  return [credit.capital_initial, credit.date_deblocage, credit.duree_mois].every((v) => estRenseigne(v))
    && Math.trunc(montantEnNombre(credit.duree_mois)) > 0;
}

/** Un taux SAISI qui se lit et n'est pas négatif ; « 0 » en est un (PTZ). */
const tauxSaisi = (credit: Pick<Credit, "taux_nominal_pct">): boolean =>
  estRenseigne(credit.taux_nominal_pct) && tauxLisible(credit.taux_nominal_pct)
  && montantEnNombre(credit.taux_nominal_pct) >= 0;

/** La mensualité et le capital restant dû ne se calculent que quand le taux, la
 *  durée (non nulle), le capital emprunté ET la date de début sont tous
 *  SAISIS. Rien ne se déduit d'autre chose : plus de taux tiré d'une
 *  mensualité, pas de capital emprunté compté dû sans ces quatre données.
 *  Un type de prêt « Autre » ne se calcule pas : sa forme n'est pas connue.
 *  Jumelle de
 *  `bilan_credits.mensualite_et_crd_calculables`. */
export function mensualiteEtCrdCalculables(
  credit: Pick<Credit, "capital_initial" | "date_deblocage" | "duree_mois" | "taux_nominal_pct" | "nature">,
): boolean {
  if (credit.nature === "autre") return false;
  return capitalDebutEtDureeSaisis(credit) && tauxSaisi(credit);
}

/** Ce qui manque au calcul. L'écran ne le signale pas. Une durée nulle, un
 *  taux négatif ou illisible
 *  manquent aussi. Jumelle de `bilan_credits.champs_manquants`. */
export function champsManquants(credit: Credit): string[] {
  const manquants: string[] = [];
  if (!estRenseigne(credit.capital_initial)) manquants.push("capital_initial");
  if (!tauxSaisi(credit)) manquants.push("taux_nominal_pct");
  if (!estRenseigne(credit.duree_mois) || Math.trunc(montantEnNombre(credit.duree_mois)) <= 0) {
    manquants.push("duree_mois");
  }
  if (!estRenseigne(credit.date_deblocage)) manquants.push("date_deblocage");
  // Un CRD SAISI sans date ne veut rien dire : il vieillit sans qu'on sache de combien.
  if (estRenseigne(credit.capital_restant_du) && !estRenseigne(credit.date_valorisation)) {
    manquants.push("date_valorisation");
  }
  if (TYPES_IMMOBILIERS.includes(credit.type) && !credit.bien_id) manquants.push("bien_id");
  return manquants;
}

export function detailCredit(
  saisi: Credit, parametres: ParametresBilan | undefined, au: Date = new Date(),
): DetailCredit {
  /* Un champ vide reste vide, rien ne s'y déduit ; le crédit se calcule tel
     que saisi. */
  const credit = saisi;
  const capital = montantEnNombre(credit.capital_initial);
  const tauxAnnuel = montantEnNombre(credit.taux_nominal_pct);
  const duree = Math.trunc(montantEnNombre(credit.duree_mois));
  const periodicite = credit.periodicite ?? "mensuelle";
  const parAn = ECHEANCES_PAR_AN[periodicite] ?? 12;
  const echeances = Math.trunc((duree * parAn) / 12);
  const taux = tauxDePeriode(tauxAnnuel, periodicite);
  // Un prêt relais ne sert que ses intérêts, comme un in fine.
  const nature = credit.nature === "relais" ? "in_fine" : credit.nature ?? "amortissable";
  const differeEcheances = nature === "in_fine" ? 0 : Math.trunc(
    (Math.trunc(montantEnNombre(credit.differe_mois)) * parAn) / 12,
  );
  // Les échéances qui amortissent, après le différé.
  const amorties = echeances - differeEcheances;
  /* Rien de calculé sans les quatre données
     SAISIES (`mensualiteEtCrdCalculables`). Une durée nulle ou un différé qui
     la couvre ne donnent rien (la mensualité vaudrait le capital) ;
     un taux vide n'est pas 0 % ; un taux négatif n'est pas un prêt. Un
     0 % saisi reste un prêt à taux zéro. Jumelle de `bilan_credits.detail_credit`. */
  const reconstituable = mensualiteEtCrdCalculables(saisi) && capital > 0 && echeances > 0
    && (nature === "in_fine" || amorties > 0);
  const mois = moisEcoules(credit.date_deblocage, au);
  const payees = mois === null ? null : Math.trunc((mois * parAn) / 12);

  /* L'échéance de la période en cours. Pendant un
     différé PARTIEL, les intérêts seuls ; pendant un différé TOTAL, rien (les
     intérêts se capitalisent) ; après, le capital (capitalisé en différé
     total) s'amortit sur les échéances qui restent. */
  const baseAmortie = nature === "differe_total" ? capital * (1 + taux) ** differeEcheances : capital;
  let calculee = 0;
  if (reconstituable) {
    if (nature === "in_fine") calculee = capital * taux;
    else if (differeEcheances > 0 && payees !== null && payees < differeEcheances) {
      calculee = nature === "differe_total" ? 0 : capital * taux;
    } else calculee = mensualiteAmortissable(baseAmortie, taux, amorties);
  }
  const forcee = estRenseigne(credit.mensualite);
  const mensualite = forcee ? montantEnNombre(credit.mensualite) : calculee;
  /* Pendant le différé, l'échéance d'après et sa date,
     pour l'écran (« puis X €/mois à partir du … ») et l'échéancier. */
  const enDiffere = reconstituable && nature !== "in_fine" && differeEcheances > 0
    && payees !== null && payees < differeEcheances;
  const debutSaisi = jourIso(credit.date_deblocage);
  const echeanceApresDiffere = enDiffere && !forcee && debutSaisi !== null
    ? mensualiteAmortissable(baseAmortie, taux, amorties) : null;

  let crdCalcule: number | null = null;
  if (reconstituable && payees !== null) {
    if (nature === "in_fine") crdCalcule = payees < echeances ? capital : 0;
    else if (payees < differeEcheances) {
      crdCalcule = nature === "differe_total" ? capital * (1 + taux) ** payees : capital;
    } else crdCalcule = capitalRestantDu(baseAmortie, taux, amorties, payees - differeEcheances);
  }
  /* Sans les quatre données, rien ne se CALCULE (mensualité, amortissement) ;
     pas de capital déduit d'une échéance saisie sans taux. Le capital
     restant dû d'un in fine ou d'un relais
     EST son capital emprunté saisi tant que le terme n'est pas passé (un terme
     inconnu ne l'est pas) : une lecture, pas un calcul ; sa mensualité reste
     vide sans taux. Jumelle de `bilan_credits.detail_credit`. */
  const capitalEmprunte = montantEnNombre(saisi.capital_initial);
  // Le terme se lit sur `termine` plus bas (date de fin, durée restante saisies, puis fin prévisionnelle).
  if (crdCalcule === null && nature === "in_fine" && capitalEmprunte > 0 && !estRenseigne(saisi.capital_restant_du)) {
    crdCalcule = capitalEmprunte;
  }
  /* Un crédit qui n'a pas commencé ne doit rien encore (passif) et ne
     pèse ni dans l'endettement ni dans les charges (`aVenir`). */
  const debut = jourIso(credit.date_deblocage);
  const aVenir = debut !== null && texteIso(debut) > texteIso(jourDe(au));
  /* Seul un capital restant dû SAISI fait foi sans les quatre données. */
  const crdSaisi = estRenseigne(saisi.capital_restant_du);
  let crd = aVenir ? 0 : crdSaisi ? montantEnNombre(credit.capital_restant_du) : (crdCalcule ?? 0);
  /* LA DATE DE FIN SAISIE PRIME : la durée restante s'en
     calcule. Jumelle de `bilan_credits.detail_credit`. */
  const moisJusquA = (fin: string) => {
    // ISO seul, comme le serveur : `date_fin` d'un crédit d'avant est du texte
    // libre, et « 06/11/2032 » se lirait à l'américaine.
    if (!/^\d{4}-\d{2}-\d{2}/.test(fin)) return null;
    const date = new Date(fin.slice(0, 10));
    if (Number.isNaN(date.getTime())) return null;
    const ecart = (date.getFullYear() - au.getFullYear()) * 12 + (date.getMonth() - au.getMonth());
    return Math.max(ecart, 0);
  };
  const dureeJusquALaFin = estRenseigne(credit.date_fin) ? moisJusquA(credit.date_fin!) : null;
  const dureeRestante = estRenseigne(credit.duree_restante_mois)
    ? Math.trunc(montantEnNombre(credit.duree_restante_mois))
    : dureeJusquALaFin !== null ? dureeJusquALaFin
      : (duree > 0 && payees !== null
        ? Math.max(duree - Math.trunc((payees * 12) / parAn), 0)
        : null);

  const assurance = credit.assurance ?? {};
  let prime = montantEnNombre(assurance.prime_mensuelle);
  /* Sur le capital SAISI : un capital déduit ne fait pas une prime,
     le bilan imprimé n'en compterait pas (`saisies_du_credit`). */
  const capitalSaisi = montantEnNombre(saisi.capital_initial);
  if (!prime && montantEnNombre(assurance.taux_pct) && capitalSaisi) {
    // Le taux d'assurance porte sur le capital INITIAL : convention des
    // offres de prêt en France.
    prime = (capitalSaisi * montantEnNombre(assurance.taux_pct)) / 100 / 12;
  }

  let coutTotal: number | null = null;
  if (reconstituable) {
    if (nature === "in_fine") coutTotal = capital * taux * echeances;
    else {
      // Les intérêts du différé partiel (payés), puis l'amortissement.
      const interetsDiffere = nature === "differe_total" ? 0 : capital * taux * differeEcheances;
      coutTotal = interetsDiffere + mensualiteAmortissable(baseAmortie, taux, amorties) * amorties - capital;
    }
  }
  const assuranceTotale = duree > 0 ? prime * duree : null;
  const coutTotalCredit = coutTotal !== null ? coutTotal + (assuranceTotale ?? 0) : null;
  const montantTotalRembourse = coutTotalCredit !== null ? capital + coutTotalCredit : null;

  /* UN CRÉDIT TERMINÉ NE PÈSE PLUS. Jumelle de
     `bilan_credits.detail_credit` : date de fin saisie passée ; sans elle,
     durée restante saisie à zéro (elle prime sur déblocage + durée : un prêt
     allongé n'est pas fini) ; sinon fin prévisionnelle passée. Absente ou
     illisible, il est en cours. */
  const dateFin = dateFinPrevisionnelle(credit, duree, dureeRestante, au);
  const aujourdhui = texteIso(jourDe(au));
  const fin = jourIso(dateFin);
  const termine = jourIso(credit.date_fin) === null && dureeRestante !== null
    && estRenseigne(credit.duree_restante_mois)
    ? dureeRestante <= 0
    : fin !== null && texteIso(fin) < aujourdhui;
  /* Un capital restant dû CALCULÉ vaut 0 dès que le crédit est
     terminé (date de fin saisie passée, durée restante saisie à zéro, fin
     prévisionnelle passée) : un in
     fine soldé ou un prêt remboursé par anticipation restait au passif pour son
     capital. Un capital SAISI est soldé plus bas. Jumelle de
     `bilan_credits.detail_credit`. */
  if (termine && crdCalcule !== null) crdCalcule = 0;
  if (termine && !crdSaisi) crd = 0;

  /* Le capital saisi, vieilli depuis sa date : il faut le taux SAISI et
     l'échéance (sans taux, rien ne vieillit) ; un in
     fine n'amortit rien ; un différé lu pendant son différé non plus
     (raccourci du serveur), après il s'amortit ; un crédit à venir ne doit
     rien encore. Une date de fin dépassée solde le prêt. Jumelle de
     `bilan_credits.detail_credit`. */
  let capitalRestantDuRecalcule = false;
  let echeanceSousInterets = false;
  const luLe = jourIso(credit.date_valorisation);
  // Un prêt « Autre » ne se calcule pas, son capital saisi ne vieillit pas.
  let vieillissable = crdSaisi && !aVenir && luLe !== null && estRenseigne(saisi.taux_nominal_pct)
    && credit.nature !== "autre";
  if (vieillissable && luLe !== null && (nature === "differe_partiel" || nature === "differe_total")) {
    const debloque = jourIso(credit.date_deblocage);
    vieillissable = debloque !== null && texteIso(luLe)
      >= texteIso(plusMois(debloque, Math.trunc(montantEnNombre(credit.differe_mois))));
  }
  if (
    vieillissable && luLe !== null && mensualite > 0 && nature !== "in_fine"
  ) {
    echeanceSousInterets = mensualite <= crd * taux;
    const tombees = echeancesEntre(luLe, jourDe(au), parAn);
    if (tombees > 0) {
      crd = derouler(crd, taux, mensualite, tombees);
      capitalRestantDuRecalcule = true;
    }
  }
  /* Un crédit terminé solde le prêt, in fine compris. Un capital restant dû
     SAISI aussi, même sans taux ni date
     (remboursé par anticipation, relevé d'avant la fin) : il quitte le passif
     et les totaux ; le chiffre lu restait. Jumelle de
     `bilan_credits.detail_credit`. */
  if (termine && crdSaisi && crd > 0) {
    crd = 0;
    capitalRestantDuRecalcule = true;
  }
  const ecartCrdPct = crdSaisi && !aVenir && crdCalcule && crdCalcule > 0
    ? (Math.abs(crd - crdCalcule) / crdCalcule) * 100
    : null;

  return {
    credit: saisi, mensualite, mensualiteCalculee: calculee, mensualiteForcee: forcee,
    mensualiteAssurance: prime, mensualiteAvecAssurance: mensualite + prime,
    /* L'ÉCHÉANCE RAMENÉE AU MOIS. Miroir de
       `bilan_credits.detail_credit` : `mensualite` est l'échéance de la
       PÉRIODE, et les additionner comme des mensualités multipliait le taux
       d'endettement par trois sur un prêt trimestriel. L'échéance brute
       reste servie : c'est elle que la banque prélève. */
    mensualiteEquivalente: (mensualite * parAn) / 12,
    mensualiteAvecAssuranceEquivalente: (mensualite * parAn) / 12 + prime,
    echeancesParAn: parAn,
    capitalRestantDu: crd, capitalRestantDuCalcule: crdCalcule,
    capitalRestantDuRecalcule, echeanceSousInterets, ecartCrdPct,
    /* Le seuil d'alerte est la SEULE chose que `parametres` sert ici : sans
       référentiel encore chargé, le capital restant dû se calcule quand même
       et c'est l'alerte qui attend (`passifDuBilan`). */
    ecartCrdSignale: ecartCrdPct !== null && parametres !== undefined
      && ecartCrdPct > parametres.endettement.ecart_crd_alerte_pct,
    dureeRestanteMois: dureeRestante,
    dateFin,
    termine,
    aVenir,
    apresDiffere: echeanceApresDiffere !== null && debutSaisi !== null
      ? {
        mensualiteAvecAssuranceEquivalente: (echeanceApresDiffere * parAn) / 12 + prime,
        // Le différé se compte en échéances : un trimestriel de 10 mois en diffère 3, soit 9 mois.
        aPartirDu: texteIso(plusMois(debutSaisi, (differeEcheances * 12) / parAn)),
      }
      : null,
    coutTotal, assuranceTotale, coutTotalCredit, montantTotalRembourse,
    // Une valeur calculée n'est pas un manque : le champ la montre et elle compte.
    reconstituable, champsManquants: champsManquants(credit),
  };
}

function dateFinPrevisionnelle(
  credit: Credit, duree: number, dureeRestante: number | null, au: Date,
): string | null {
  if (estRenseigne(credit.date_fin)) return credit.date_fin!.slice(0, 10);
  if (credit.date_deblocage && duree > 0) {
    /* Le jour du déblocage se garde (débloqué le
       15/03/2020 sur 240 mois : fin le 15/03/2040, pas le 01/03/2040). */
    const depart = jourIso(credit.date_deblocage);
    return depart === null ? null : texteIso(plusMois(depart, duree));
  }
  if (dureeRestante) {
    return premierDuMois(au.getFullYear(), au.getMonth() + dureeRestante);
  }
  return null;
}

/** Le premier du mois en ISO, écrit à la main. `toISOString` convertirait
 *  minuit LOCAL en UTC et rendrait la veille à Paris : la date de fin d'un
 *  prêt tomberait un mois trop tôt un jour sur deux. */
function premierDuMois(annee: number, moisIndex: number): string {
  const a = annee + Math.floor(moisIndex / 12);
  const m = ((moisIndex % 12) + 12) % 12 + 1;
  return `${a}-${String(m).padStart(2, "0")}-01`;
}

export interface SyntheseCredits {
  lignes: DetailCredit[];
  passifTotal: number;
  mensualitesTotales: number;
  mensualitesAvecAssurance: number;
  tauxEndettementPct: number | null;
  tauxEndettementBancairePct: number | null;
  capaciteResiduelleMensuelle: number | null;
  /** La base du taux bancaire, dite sous
   *  le taux. Les revenus mensuels retenus (loyers pondérés) et les loyers
   *  annuels qui y entrent, pondération faite ; 0 sans loyer. */
  revenusRetenusMensuels: number;
  loyersRetenusAnnuels: number;
  echeancier: {
    creditId: string; libelle: string; dateFin: string;
    mensualiteLiberee: number; cumulee: number;
  }[];
}

export function syntheseCredits(
  credits: Credit[], parametres: ParametresBilan,
  /** `brutLocatif` : les loyers bruts ; à défaut, le net locatif tient lieu de loyers. */
  revenus: { netRecurrent: number; netLocatif: number; brutLocatif?: number; pensionsVersees?: number },
  au: Date = new Date(),
): SyntheseCredits {
  const lignes = credits.map((c) => detailCredit(c, parametres, au));
  /* Ramenées au mois avant d'être additionnées ; les
     crédits TERMINÉS n'y entrent plus (`termine`), ni dans l'échéancier. */
  const enCours = lignes.filter((l) => !l.termine && !l.aVenir);
  const mensualitesAvecAssurance = enCours.reduce(
    (s, l) => s + l.mensualiteAvecAssuranceEquivalente, 0,
  );
  const ponderation = parametres.endettement.ponderation_locative_pct / 100;
  const revenusMensuels = revenus.netRecurrent / 12;
  /* LES DEUX TAUX, jamais confondus : le brut rapporte les mensualités aux
     revenus tels quels, le bancaire pondère les revenus locatifs (méthode
     de place). Un chiffre unique n'existe pas.

     Revenus nets avant impôt, loyers à 70 %.
     Les loyers retenus sont les loyers BRUTS à 70 % : pondérer leur net après
     prélèvements sociaux (82,8 %) les comptait pour 58 %. Même formule au
     serveur (`bilan_credits.synthese`). */
  const loyersRetenus = (revenus.brutLocatif ?? revenus.netLocatif) * ponderation;
  const revenusBancaires = (revenus.netRecurrent - revenus.netLocatif + loyersRetenus) / 12;
  const seuil = parametres.endettement.seuil_max_pct;
  /* LES PENSIONS VERSÉES S'AJOUTENT AUX CHARGES, méthode
     bancaire : le taux bancaire et la capacité les comptent, le taux brut non. */
  const chargesBancaires = mensualitesAvecAssurance + (revenus.pensionsVersees ?? 0) / 12;

  /* Ce qui se libère à la fin : pendant un différé, l'échéance d'après (sinon
     un différé total sortirait de l'échéancier, un partiel n'y libérerait que
     ses intérêts). */
  const liberee = (l: DetailCredit) => l.apresDiffere?.mensualiteAvecAssuranceEquivalente
    ?? l.mensualiteAvecAssuranceEquivalente;
  const etapes = enCours
    .filter((l) => l.dateFin && liberee(l) > 0)
    .map((l) => ({
      creditId: l.credit.id,
      libelle: l.credit.libelle || l.credit.type,
      dateFin: l.dateFin!,
      mensualiteLiberee: liberee(l),
      cumulee: 0,
    }))
    .sort((a, b) => a.dateFin.localeCompare(b.dateFin));
  let cumul = 0;
  for (const etape of etapes) {
    cumul += etape.mensualiteLiberee;
    etape.cumulee = cumul;
  }

  return {
    lignes,
    passifTotal: lignes.reduce((s, l) => s + l.capitalRestantDu, 0),
    mensualitesTotales: enCours.reduce((s, l) => s + l.mensualiteEquivalente, 0),
    mensualitesAvecAssurance,
    tauxEndettementPct: revenusMensuels > 0
      ? (mensualitesAvecAssurance / revenusMensuels) * 100 : null,
    tauxEndettementBancairePct: revenusBancaires > 0
      ? (chargesBancaires / revenusBancaires) * 100 : null,
    capaciteResiduelleMensuelle: revenusBancaires > 0
      ? (revenusBancaires * seuil) / 100 - chargesBancaires : null,
    revenusRetenusMensuels: revenusBancaires,
    loyersRetenusAnnuels: loyersRetenus,
    echeancier: etapes,
  };
}

/** Le préfixe qui désigne un bien de la fiche dans `credit.bien_id`. Même
 *  convention qu'au serveur (`donnees_bilan.PREFIXE_BIEN`). */
export const PREFIXE_BIEN = "bien:";

/** Le passif du foyer, sans compter deux fois la même dette.
 *
 *  MIROIR DE `donnees_bilan._passif` AU SERVEUR, et il fallait bien qu'il
 *  existe : la tuile « Patrimoine net » de la fiche sommait `creditsEnCours`
 *  (la forme d'avant le bloc) et les cases `creditRestant` des biens, en
 *  ignorant la liste `credits`. Sur une fiche remplie avec le bloc Crédits,
 *  elle ne déduisait donc RIEN, et l'écran contredisait le document que le
 *  client signe.
 *
 *  Deux endroits portent une dette immobilière : le bloc Crédits, qui
 *  recalcule le capital restant dû et fait foi, et la case `creditRestant`
 *  d'un bien, forme d'avant. La règle suit le rattachement : un bien qu'un
 *  crédit désigne par `bien_id` a sa dette dans le bloc, sa case est
 *  ignorée ; un bien dont aucun crédit ne parle garde la sienne, sinon une
 *  fiche remplie à l'ancienne sortirait un net gonflé de toute sa dette.
 *
 *  UN CRÉDIT QUI NE CONNAÎT PAS SON CAPITAL RESTANT DÛ NE FAIT PAS FOI.
 *  Rattaché à la maison sans date de déblocage, il compterait 0 et
 *  retirerait la case du bien : le patrimoine net gonflerait le temps de
 *  compléter le crédit. La case du bien reste
 *  comptée tant qu'aucun crédit qui le désigne ne sait dire sa dette
 *  (`crdConnu`). */
export function passifDuBilan(
  credits: Credit[],
  biens: { creditRestant?: string }[],
  parametres?: ParametresBilan,
  au: Date = new Date(),
): number {
  return lignesDuPassif(credits, biens, parametres, au).reduce((somme, ligne) => somme + ligne.montant, 0);
}

/** Le passif ligne à ligne, pour le répartir
 *  entre les détenteurs ; `passifDuBilan` en est la somme, au centime. Une
 *  ligne par crédit (son capital restant dû), puis une par case
 *  `creditRestant` d'un bien qu'aucun crédit connu ne finance (`bienRang`). */
export function lignesDuPassif(
  credits: Credit[],
  biens: { creditRestant?: string }[],
  parametres?: ParametresBilan,
  au: Date = new Date(),
): { montant: number; credit?: Credit; bienRang?: number }[] {
  const details = credits.map((credit) => detailCredit(credit, parametres, au));
  const finances = new Set(
    details
      .filter((detail) => detail.credit.bien_id && crdConnu(detail.credit, detail))
      .map((detail) => detail.credit.bien_id as string),
  );
  return [
    ...details.map((detail) => ({ montant: detail.capitalRestantDu, credit: detail.credit })),
    ...biens.flatMap((bien, rang) => (finances.has(`${PREFIXE_BIEN}${rang}`)
      ? [] : [{ montant: montantEnNombre(bien.creditRestant), bienRang: rang }])),
  ];
}

/** Le crédit sait-il dire son capital restant dû : saisi, ou recalculable
 *  (capital, durée, taux ET date de déblocage). Sans l'un ni l'autre, il
 *  vaut 0 au passif et ne remplace pas la case du bien qu'il désigne. */
export function crdConnu(credit: Credit, detail: DetailCredit): boolean {
  return estRenseigne(credit.capital_restant_du) || detail.capitalRestantDuCalcule !== null;
}


/* --- Les crédits des fiches d'avant le bloc -----------------------------
 *
 * `creditsEnCours` portait quatre champs. Ils restent écrits et lus, et se
 * projettent en crédits INCOMPLETS : rien n'est reconstitué (on ne devine
 * ni le capital initial ni le taux), rien n'est perdu, et l'écran dit ce
 * qui manque. */

interface CreditHistorique {
  type?: string;
  capitalRestant?: string;
  mensualite?: string;
  echeanceFin?: string;
  attribution?: string;
}

/** Ce qui ne se reconnaît pas devient « autre » : deviner « immobilier »
 *  imposerait un bien financé qui n'existe peut-être pas. */
const TYPES_HISTORIQUES: Record<string, string> = {
  immobilier: "immo_rp",
  "résidence principale": "immo_rp",
  "residence principale": "immo_rp",
  locatif: "immo_locatif",
  consommation: "consommation",
  conso: "consommation",
  auto: "auto",
  travaux: "travaux",
  professionnel: "professionnel",
};

export function projeterCreditsHistoriques(anciens: CreditHistorique[] | undefined): Credit[] {
  return (anciens ?? [])
    .filter((a) => estRenseigne(a.capitalRestant) || estRenseigne(a.mensualite))
    .map((ancien, rang) => ({
      id: `historique:${rang}`,
      origine: "historique",
      type: TYPES_HISTORIQUES[(ancien.type ?? "").trim().toLowerCase()] ?? "autre",
      libelle: (ancien.type ?? "").trim() || "Crédit",
      titulaire: (ancien.attribution === "personne1" || ancien.attribution === "personne2"
        ? ancien.attribution
        : "foyer") as TitulaireRevenu,
      capital_restant_du: ancien.capitalRestant ?? "",
      mensualite: ancien.mensualite ?? "",
      date_fin: ancien.echeanceFin ?? "",
      nature: "amortissable",
      periodicite: "mensuelle",
    } as Credit));
}
