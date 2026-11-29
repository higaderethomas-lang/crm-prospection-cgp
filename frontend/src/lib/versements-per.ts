/**
 * LES VERSEMENTS PER REMONTENT DANS « DÉDUCTIONS ». Un PER (ou un PERP) qui porte
 * des versements programmés (ex. 200 €/mois) crée dans « Déductions, réductions
 * et crédits d'impôt » une ligne « Versements PER » au nom de son titulaire :
 * douze mensualités (2 400 €) plus les versements complémentaires datés de
 * l'année en cours. Le CGP n'a pas à la ressaisir.
 *
 * LA RÈGLE DE RECALCUL (une saisie du CGP prime, jamais écrasée) :
 * - la ligne porte `remplace` = `per:<rang du placement>:<attribution>` et
 *   `montantCalcule`, le dernier montant que l'outil y a écrit ;
 * - tant que `montant` vaut `montantCalcule`, le CGP n'y a pas touché : la ligne
 *   suit le PER (montant recalculé, ligne retirée quand le PER n'a plus de
 *   versement) ;
 * - dès que le CGP change le montant, il prime : plus aucun recalcul ne le
 *   touche, la ligne reste même si le PER perd ses versements ;
 * - une ligne « Versements PER » saisie à la main (sans `remplace`)
 *   est adoptée par le premier PER sans ligne, comme une saisie du CGP : jamais
 *   deux déductions pour un même versement ;
 * - une ligne retirée à la main revient tant que le PER porte des versements :
 *   pour l'écarter, le CGP met son montant à 0.
 * Le titulaire n'est pas stocké : l'écran le lit dans l'attribution de la clé.
 * La règle s'applique à l'ouverture de la fiche (`assemblerFiche`, sur la
 * fiche servie comme sur la locale : rien ne passe pour modifié) puis à chaque
 * saisie d'un placement.
 *
 * raccourci: le placement n'a pas d'identifiant, la ligne le désigne par son
 * rang et son titulaire. « Dupliquer » décale les clés des PER placés après la
 * copie (`decalerVersementsPer`) et copie un PER sans ses versements
 * (`copieSansVersements`) : la copie, à compléter, ne déduit pas une seconde
 * fois les versements de l'original. Supprimer un placement placé avant un PER
 * dont la ligne a été modifiée laisse encore cette ligne et en crée une neuve
 * (jamais au nom d'un autre titulaire). Plafond : rare, le CGP retire la ligne en
 * trop. Upgrade : un identifiant stable par placement.
 *
 * CE QUI SE DÉDUIT DE L'ANNÉE :
 * - un PER ouvert dans l'année : les mensualités à compter du mois d'ouverture,
 *   plus le versement initial (`totalVersements`, daté de l'ouverture) ; ouvert
 *   une année à venir, rien ;
 * - LF 2026 (loi n° 2026-103 du 19 février 2026, art. 9 ; CGI art. 163
 *   quinvicies, dernier alinéa ; BOFiP ACTU-2026-00106) : un versement n'est
 *   plus déductible quand le titulaire a 70 ans ou plus À LA DATE DU VERSEMENT.
 *   Une mensualité se lit au 1er du mois ; une naissance réduite à l'année, au
 *   1er janvier ; sans date de naissance, aucun contrôle ;
 * - le plafond disponible du titulaire borne la déduction dans l'impôt estimé
 *   (`estimation-impot.deductionsRetenues`), pas le montant de la ligne.
 */
import type { LigneDispositif } from "@/lib/bilan-fiscalite";
import { montantEnNombre } from "@/lib/formats";
import { dateNaissanceIso } from "@/lib/date-locale";

const DISPOSITIF_VERSEMENTS_PER = "Versements PER";

/** Les types de placement dont les versements volontaires se déduisent du
 *  revenu global (CGI art. 163 quatervicies) ; « PER » : le libellé d'avant.
 *  Le PERP aussi, même article et même plafond.
 *  PERCO, Madelin et article 83 (PERO), non : leurs versements ne sont pas une
 *  déduction du revenu global (épargne salariale, déduction du bénéfice
 *  professionnel, cotisations obligatoires retenues sur le salaire). */
const TYPES_PER = new Set(["PER individuel", "PER", "PERP"]);

/** Une ligne de déduction « Versements PER » : une ligne de dispositif et son
 *  dernier montant calculé. */
export type LigneVersementsPer = LigneDispositif;

type PlacementPer = {
  type?: string; attribution?: string;
  versementsReguliers?: "oui" | "non" | ""; versementMensuel?: string;
  versementsComplementaires?: { montant: string; date: string }[];
  dateOuverture?: string; totalVersements?: string;
};

/** La date de naissance d'un titulaire, lue dans l'attribution de son PER. */
export type DateNaissanceDe = (attribution: string) => string | undefined;

/** Une date saisie (« JJ/MM/AAAA », ISO, ou l'année seule), en temps UTC ; une
 *  année seule se lit au 1er janvier. `null` illisible. */
function instantSaisi(texte: string | undefined): { instant: number; mois: number | null; annee: number } | null {
  const t = (texte ?? "").trim();
  if (/^\d{4}$/.test(t)) return { instant: Date.UTC(Number(t), 0, 1), mois: null, annee: Number(t) };
  const iso = dateNaissanceIso(t.slice(0, 10));
  if (!iso) return null;
  const [a, m, j] = iso.split("-").map(Number);
  return { instant: Date.UTC(a, m - 1, j), mois: m - 1, annee: a };
}

/** Le jour des 70 ans, en temps UTC ; `null` sans date de naissance lisible. */
function soixanteDixAns(naissance: string | undefined): number | null {
  const date = instantSaisi(naissance);
  if (!date) return null;
  const jour = new Date(date.instant);
  return Date.UTC(jour.getUTCFullYear() + 70, jour.getUTCMonth(), jour.getUTCDate());
}

/** Le montant de l'année de chaque PER qui verse : clé, montant, attribution.
 *  `dateNaissanceDe` : la date de naissance du titulaire (règle des 70 ans). */
export function versementsPerDeLAnnee(
  placements: PlacementPer[], annee = new Date().getFullYear(), dateNaissanceDe: DateNaissanceDe = () => undefined,
): { cle: string; montant: number }[] {
  return placements.flatMap((p, rang) => {
    if (!TYPES_PER.has(p.type ?? "")) return [];
    const limite = soixanteDixAns(dateNaissanceDe(p.attribution ?? ""));
    const deductible = (instant: number) => limite === null || instant < limite;
    const ouverture = instantSaisi(p.dateOuverture);
    if (ouverture && ouverture.annee > annee) return [];
    const premierMois = ouverture?.annee === annee ? ouverture.mois ?? 0 : 0;
    /* Une mensualité négative n'en est pas une ; « Non » écarte un ancien montant
       mensuel resté saisi. */
    const mensuel = p.versementsReguliers === "non" ? 0 : Math.max(montantEnNombre(p.versementMensuel ?? ""), 0);
    const mois = p.versementsReguliers === "oui" || mensuel > 0
      ? Array.from({ length: 12 }, (_, m) => m).filter((m) => m >= premierMois && deductible(Date.UTC(annee, m, 1))).length
      : 0;
    const initial = ouverture?.annee === annee && deductible(ouverture.instant) ? montantEnNombre(p.totalVersements ?? "") : 0;
    const complementaires = (p.versementsComplementaires ?? [])
      .filter((v) => /(\d{4})/.exec(v.date ?? "")?.[1] === String(annee))
      .filter((v) => deductible(instantSaisi(v.date)?.instant ?? Date.UTC(annee, 0, 1)))
      .reduce((total, v) => total + montantEnNombre(v.montant), 0);
    const montant = Math.round((mensuel * mois + initial + complementaires) * 100) / 100;
    return montant > 0 ? [{ cle: `per:${rang}:${p.attribution || "foyer"}`, montant }] : [];
  });
}

const estDuPer = (l: LigneVersementsPer) => (l.remplace ?? "").startsWith("per:");

/** Les lignes « Versements PER » des placements de rang `depuis` et après,
 *  décalées de `pas` rangs : elles suivent leur PER quand un placement s'insère avant lui
 *  (« Dupliquer »). Même liste quand aucune ne bouge. */
export function decalerVersementsPer(
  deductions: LigneVersementsPer[], depuis: number, pas: number,
): LigneVersementsPer[] {
  let bouge = false;
  const suivantes = deductions.map((ligne) => {
    const [, rang, ...attribution] = estDuPer(ligne) ? ligne.remplace!.split(":") : [];
    if (rang === undefined || !/^\d+$/.test(rang) || Number(rang) < depuis) return ligne;
    bouge = true;
    return { ...ligne, remplace: ["per", Number(rang) + pas, ...attribution].join(":") };
  });
  return bouge ? suivantes : deductions;
}

/** La copie d'un placement, PER sans ses versements (programmés et
 *  complémentaires) : dupliquer un PER ne crée pas une seconde déduction des
 *  mêmes versements. Un autre placement se copie tel quel. */
export function copieSansVersements<P extends PlacementPer>(placement: P): P {
  if (!TYPES_PER.has(placement.type ?? "")) return placement;
  return { ...placement, versementsReguliers: "", versementMensuel: "", versementsComplementaires: [] };
}

/** Le titulaire d'une ligne « Versements PER », lu dans sa clé
 *  (`per:<rang>:<attribution>`). */
export function attributionDeLaLigne(ligne: LigneVersementsPer): string | null {
  return estDuPer(ligne) ? ligne.remplace!.split(":").slice(2).join(":") || null : null;
}
const intacte = (l: LigneVersementsPer) => montantEnNombre(l.montant) === montantEnNombre(l.montantCalcule ?? "");

/** Les déductions, lignes PER recalculées selon la règle ci-dessus. Rend la
 *  MÊME liste quand rien ne change (pas de rendu ni d'enregistrement pour rien). */
export function synchroniserVersementsPer(
  deductions: LigneVersementsPer[],
  calcules: { cle: string; montant: number }[],
): LigneVersementsPer[] {
  const parCle = new Map(calcules.map((c) => [c.cle, c]));
  const suivantes: LigneVersementsPer[] = [];
  for (const ligne of deductions) {
    if (!estDuPer(ligne)) { suivantes.push(ligne); continue; }
    const calcul = parCle.get(ligne.remplace!);
    parCle.delete(ligne.remplace!);
    if (!calcul) {
      if (!intacte(ligne)) suivantes.push(ligne);
      continue;
    }
    suivantes.push(intacte(ligne)
      ? { ...ligne, montant: String(calcul.montant), montantCalcule: String(calcul.montant) }
      : ligne);
  }
  for (const calcul of parCle.values()) {
    const manuelle = suivantes.findIndex((l) => !l.remplace && l.dispositif === DISPOSITIF_VERSEMENTS_PER);
    if (manuelle >= 0) {
      suivantes[manuelle] = { ...suivantes[manuelle], remplace: calcul.cle };
      continue;
    }
    suivantes.push({
      dispositif: DISPOSITIF_VERSEMENTS_PER, montant: String(calcul.montant), anneeFin: "",
      remplace: calcul.cle, montantCalcule: String(calcul.montant),
    });
  }
  return JSON.stringify(suivantes) === JSON.stringify(deductions) ? deductions : suivantes;
}

type PersonneNee = { dateNaissance?: string };

/** La fiche, ses déductions tenues à jour des PER : même objet quand rien ne change.
 *  `dateNaissanceDe` : sans lui, les positions `personne1` / `personne2` de la
 *  fiche ; l'écran le passe pour les attributions `personne:<id>` du foyer. */
export function synchroniserFiche<F extends {
  placementsFinanciers?: PlacementPer[]; dispositifsDeductions?: LigneVersementsPer[];
  personne1?: PersonneNee; personne2?: PersonneNee;
}>(
  fiche: F, annee = new Date().getFullYear(),
  dateNaissanceDe: DateNaissanceDe = (attribution) => (
    attribution === "personne1" ? fiche.personne1?.dateNaissance
      : attribution === "personne2" ? fiche.personne2?.dateNaissance : undefined
  ),
): F {
  const avant = fiche.dispositifsDeductions ?? [];
  const apres = synchroniserVersementsPer(avant, versementsPerDeLAnnee(fiche.placementsFinanciers ?? [], annee, dateNaissanceDe));
  return apres === avant ? fiche : { ...fiche, dispositifsDeductions: apres };
}
