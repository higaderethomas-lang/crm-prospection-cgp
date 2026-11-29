/**
 * L'épargne de précaution du foyer, côté écran.
 *
 * Elle s'indique sur le bilan, et permet, dans la base client, de filtrer
 * les personnes qui ont trop peu d'épargne de précaution.
 *
 * Le montant qui compte n'est pas le total des liquidités : un client qui a
 * 450 000 euros de côté et veut en garder 25 000 en précaution n'a pas
 * 450 000 à investir. C'est le MOBILISABLE qui alimente la proposition.
 *
 * Mêmes règles qu'au serveur (`services/bilan_precaution.py`), verrouillées
 * par le même corpus, `tools/cas_reference_bilan.json`.
 */
import { blocDuPlacement, taxesFoncieresDuFoyer } from "@/lib/bilan-patrimoine";
import { montantEnNombre } from "@/lib/formats";
import { syntheseCharges } from "@/lib/synthese-charges";
import { estRenseigne, type ParametresBilan, type TitulaireRevenu } from "@/lib/bilan-revenus";
import {
  detailCredit, projeterCreditsHistoriques, type Credit,
} from "@/lib/bilan-credits";

export const INSUFFISANTE = "insuffisante";
export const CONFORME = "conforme";
const EXCEDENTAIRE = "excedentaire";
export const NON_RENSEIGNEE = "non_renseignee";

export type StatutPrecaution =
  typeof INSUFFISANTE | typeof CONFORME | typeof EXCEDENTAIRE | typeof NON_RENSEIGNEE;


export interface SupportLiquidite {
  id: string;
  type: string;
  etablissement?: string;
  libelle?: string;
  titulaire: TitulaireRevenu;
  solde?: string;
  date_valorisation?: string;
  taux?: string;
  disponibilite?: string;
  preavis_jours?: string;
  date_deblocage?: string;
  /** L'affectation est PARTIELLE : la case dit qu'il y en a une, le montant
   *  dit combien. Un booléen seul aurait forcé le tout ou rien. */
  precaution?: boolean;
  montant_precaution?: string;
  origine?: "saisie" | "historique";
}

interface DetailSupport extends SupportLiquidite {
  soldeNombre: number;
  affecte: number;
  mobilisable: number;
}

export interface SynthesePrecaution {
  supports: DetailSupport[];
  liquiditesTotales: number;
  affectee: number;
  cible: number;
  cibleAuto: number;
  cibleMode: "auto" | "manuelle";
  cibleRenseignee: boolean;
  moisDeCharges: number;
  /** HORS emprunt : la clé dit ce qu'elle
   *  annonce. La charge d'emprunt est à côté, et `decaissementsAnnuels`
   *  est leur somme, la base de la cible. */
  chargesCourantesAnnuelles: number;
  chargeEmpruntAnnuelle: number;
  loyerResidencePrincipaleAnnuel: number;
  decaissementsAnnuels: number;
  ecart: number;
  ecartPct: number | null;
  statut: StatutPrecaution;
  mobilisable: number;
}

/** Les charges COURANTES : ce que le foyer décaisse pour vivre, HORS
 *  crédit. Même liste qu'au serveur (`bilan_precaution.CHARGES_COURANTES`).
 *
 *  LE CRÉDIT N'EST PAS UNE CHARGE COURANTE :
 *  ses mensualités font une ligne à part, `chargeEmpruntAnnuelle`, jamais
 *  additionnée aux charges courantes. Le champ `chargesEmprunt` d'avant le
 *  bloc crédits reste lu, comme repli de cette ligne-là.
 *
 *  LE LOYER DE LA RÉSIDENCE PRINCIPALE en fait partie sans figurer
 *  ici : saisi au patrimoine immobilier (`residencePrincipaleLocataire`,
 *  `loyerRP` mensuel), il remonte par `loyerResidencePrincipaleAnnuel`. */

const CHARGES_COURANTES = [
  "impotRevenu", "taxeFonciere", "loyerCharges",
  "pensionsAlimentaires", "autresCharges",
  // Deux charges utiles à la préconisation. Les dons aux associations ne
  // sont pas une charge du foyer ; Fiscalité les lit (réduction d'impôt).
  "salariesDomicile",
  // La prévoyance est une charge récurrente.
  "prevoyanceCharges",
] as const;

function detailSupport(support: SupportLiquidite): DetailSupport {
  const soldeNombre = montantEnNombre(support.solde);
  // Jamais plus que le solde : une affectation supérieure au support ferait
  // une précaution qui n'existe pas.
  const affecte = support.precaution
    ? Math.min(montantEnNombre(support.montant_precaution), soldeNombre)
    : 0;
  return { ...support, soldeNombre, affecte, mobilisable: Math.max(soldeNombre - affecte, 0) };
}

export function statutPrecaution(
  affectee: number, cible: number, parametres: ParametresBilan,
): StatutPrecaution {
  if (cible <= 0) return NON_RENSEIGNEE;
  if (affectee < cible) return INSUFFISANTE;
  const plafond = (cible * parametres.precaution.seuil_excedent_pct) / 100;
  return affectee > plafond ? EXCEDENTAIRE : CONFORME;
}

/** Les liquidités des fiches d'AVANT le bloc, lues comme des supports.
 *  Elles s'arrêtent dès qu'un support est saisi, sinon les liquidités
 *  seraient comptées deux fois. */
function supportsProjetes(
  fiche: Record<string, unknown>, supports: SupportLiquidite[],
): SupportLiquidite[] {
  if (supports.length > 0) return [];
  const cases: [string, TitulaireRevenu, string][] = [
    ["liquidites", "foyer", "Liquidités déclarées (commun)"],
    ["liquiditesPersonne1", "personne1", "Liquidités déclarées"],
    ["liquiditesPersonne2", "personne2", "Liquidités déclarées"],
  ];
  const declarees = cases
    .filter(([cle]) => estRenseigne(fiche[cle] as string | undefined))
    .map(([cle, titulaire, libelle]): SupportLiquidite => ({
      id: `historique:${cle}`, origine: "historique", type: "compte_courant",
      libelle, titulaire, solde: String(fiche[cle] ?? ""), disponibilite: "immediate",
      precaution: false, montant_precaution: "",
    }));
  const lignes = Array.isArray(fiche.placementsFinanciers) ? fiche.placementsFinanciers : [];
  const disponibilites = lignes
    .filter((p) => blocDuPlacement(p) === "disponibilites")
    .map((p, rang): SupportLiquidite => ({
      id: `disponibilite:${rang}`, origine: "historique", type: "compte_courant",
      libelle: p.type || "Disponibilités", titulaire: "foyer", solde: String(p.encours ?? ""),
      disponibilite: "immediate", precaution: false, montant_precaution: "",
    }));
  return [...declarees, ...disponibilites];
}

/** Les mensualités du bloc crédits, ramenées à l'année. NULLES
 *  quand le bloc n'est pas rempli : c'est alors `chargesEmprunt`, le champ
 *  d'avant, qui porte la charge d'emprunt. Compter les deux doublerait la
 *  charge d'un foyer en cours de reprise. */
function mensualitesDeCreditAnnuelles(
  fiche: Record<string, unknown>, parametres: ParametresBilan,
): number | null {
  const saisis = (fiche.credits as Credit[]) ?? [];
  const lignes = saisis.length > 0
    ? saisis
    : projeterCreditsHistoriques(fiche.creditsEnCours as never);
  if (lignes.length === 0) return null;
  /* La mensualité EFFECTIVE, calculée ou forcée, assurance comprise : le
     foyer décaisse ce qu'il paie, pas ce qui a été tapé dans une case. Un
     crédit dont la mensualité se déduit du capital et du taux ne porte
     aucun champ `mensualite`, et le lire rendrait zéro. */
  /* LA MENSUALITÉ ÉQUIVALENTE, celle du taux d'endettement, fois douze :
     sur un prêt trimestriel l'échéance est trimestrielle mais la prime
     d'assurance est MENSUELLE, et « échéance + prime » par échéance
     oubliait deux primes sur trois (18 200 ici, 18 600 au bloc crédits).
     Un seul chiffre, même règle qu'au serveur. */
  /* Un crédit TERMINÉ ne se rembourse plus (`termine`, socle
     `credit_en_cours`) ; le bloc reste rempli, zéro et non le repli. */
  return lignes.reduce((total, credit) => {
    const detail = detailCredit(credit, parametres);
    return detail.termine || detail.aVenir ? total : total + detail.mensualiteAvecAssuranceEquivalente * 12;
  }, 0);
}

const troisCases = (champ: string) => [champ, `${champ}Personne1`, `${champ}Personne2`];

/** Ce que le foyer rembourse par an : la ligne « charge d'emprunt »,
 *  distincte des charges courantes (E4). Les mensualités viennent du bloc
 *  crédits quand il est rempli (assurance comprise), de `chargesEmprunt`
 *  sinon, jamais des deux. */
export function chargeEmpruntAnnuelle(
  fiche: Record<string, unknown>, parametres: ParametresBilan,
): number {
  const credits = mensualitesDeCreditAnnuelles(fiche, parametres);
  if (credits !== null) return credits;
  return troisCases("chargesEmprunt").reduce(
    (total, cle) => total + montantEnNombre(fiche[cle] as string | undefined), 0,
  );
}

/** Le loyer du locataire de sa résidence principale, ramené à l'année. Il
 *  ne compte que si la case est cochée : un loyer resté dans le champ après
 *  qu'on a décoché n'est plus un loyer. */
/** Autant de lignes « Autre » que nécessaire,
 *  chacune avec son libellé et son montant annuel. Jumelle de
 *  `bilan_precaution.autres_charges_lignes_annuelles`. */
/*  Trois montants, Monsieur, Madame, Commun,
 *  comme les lignes prédéfinies. `montant` reste la clé du COMMUN (la case
 *  commune d'une ligne prédéfinie est aussi la clé nue) : une ligne d'avant, à
 *  montant unique, se lit commune sans réécriture. */
export type AutreCharge = {
  id: string; libelle: string; montant: string;
  montantPersonne1?: string; montantPersonne2?: string;
};

/** Les cases d'une autre charge, dans l'ordre de `casesDuMontant` : personne 1,
 *  personne 2, commun. */
export const CASES_AUTRE_CHARGE = ["montantPersonne1", "montantPersonne2", "montant"] as const;

/** Le montant annuel d'une autre charge, ses trois cases additionnées.
 *  Jumelle de `bilan_precaution.montant_autre_charge`. */
export function montantAutreCharge(ligne: Partial<AutreCharge>): number {
  return CASES_AUTRE_CHARGE.reduce((somme, cle) => somme + montantEnNombre(ligne?.[cle]), 0);
}

export function autresChargesLignesAnnuelles(fiche: Record<string, unknown>): number {
  const lignes = (fiche.autresChargesLignes as AutreCharge[] | undefined) ?? [];
  return lignes.reduce((somme, ligne) => somme + montantAutreCharge(ligne), 0);
}

export function loyerResidencePrincipaleAnnuel(fiche: Record<string, unknown>): number {
  if (!fiche.residencePrincipaleLocataire) return 0;
  return montantEnNombre(fiche.loyerRP as string | undefined) * 12;
}

/** L'IFI et la contribution sur les hauts revenus, cases
 *  cochées seulement. Jumelle de `bilan_precaution.charges_fiscales_cochees`. */
function chargesFiscalesCochees(fiche: Record<string, unknown>): number {
  return ([["ifi", "ifiMontant"], ["cehr", "cehrMontant"]] as const).reduce(
    (somme, [cle, montant]) => somme + (fiche[cle] ? montantEnNombre(fiche[montant] as string | undefined) : 0), 0,
  );
}

/** Ce que le foyer décaisse par an pour vivre, HORS CRÉDIT : les cinq
 *  charges saisies, le loyer de la résidence principale, l'IFI et la CEHR
 *  cochés (total « Charges annuelles du foyer »). 2 000 EUR de
 *  charges et 1 500 EUR de mensualité ne font pas 3 500 EUR de charges
 *  courantes. */
export function chargesCourantesAnnuelles(fiche: Record<string, unknown>): number {
  let total = loyerResidencePrincipaleAnnuel(fiche) + autresChargesLignesAnnuelles(fiche) + chargesFiscalesCochees(fiche);
  for (const champ of CHARGES_COURANTES) {
    if (champ === "impotRevenu") {
      total += montantEnNombre(fiche[champ] as string | undefined);
      continue;
    }
    // La ligne du foyer, reprise des biens tant qu'elle est vide (jumelle serveur).
    if (champ === "taxeFonciere") {
      total += taxesFoncieresDuFoyer(fiche, montantEnNombre);
      continue;
    }
    for (const cle of troisCases(champ)) {
      total += montantEnNombre(fiche[cle] as string | undefined);
    }
  }
  /* Les charges déductibles des biens au réel n'y sont plus : non comptées
     dans le budget. Le loyer est brut ; ces frais sont surtout la taxe foncière et les intérêts, déjà
     dans Taxes foncières et Emprunts. Ils ne jouent que sur l'imposable.
     Jumelle de `bilan_precaution.charges_courantes_annuelles`. */
  return total;
}

/** Les charges récurrentes de l'écran (carte « Charges récurrentes »),
 *  hors taxes foncières, que `syntheseCharges` ajoute. Jumelle de
 *  `bilan_precaution.CHARGES_RECURRENTES`. */
const CHARGES_RECURRENTES = [
  "loyerCharges", "salariesDomicile", "prevoyanceCharges", "pensionsAlimentaires",
  "autresCharges",
] as const;

/** « Charges annuelles du foyer »
 *  en trois lignes : récurrentes (le total de la carte : loyer de la résidence
 *  principale, lignes « Autre » et taxes foncières comprises), emprunts
 *  (mensualités x 12 assurance comprise, `chargeEmpruntAnnuelle`), fiscalité
 *  (impôt, IFI et CEHR cochés). Sans paramètres lus, aucune mensualité. Jumelle de
 *  `bilan_precaution.charges_du_foyer` : le bilan imprimé dit le même total. */
export function chargesDuFoyer(fiche: Record<string, unknown>, parametres: ParametresBilan | undefined) {
  const recurrentes = CHARGES_RECURRENTES.reduce(
    (total, champ) => total + troisCases(champ).reduce((t, cle) => t + montantEnNombre(fiche[cle] as string | undefined), 0),
    loyerResidencePrincipaleAnnuel(fiche) + autresChargesLignesAnnuelles(fiche),
  );
  return syntheseCharges({
    recurrentes,
    emprunts: parametres ? chargeEmpruntAnnuelle(fiche, parametres) : 0,
    taxesFoncieres: taxesFoncieresDuFoyer(fiche, montantEnNombre),
    impotRevenu: montantEnNombre(fiche.impotRevenu as string | undefined),
    ifi: chargesFiscalesCochees(fiche), cehr: 0,
  });
}

/** Charges courantes ET charge d'emprunt : tout ce qui sort chaque année.
 *  La base de la cible de précaution et de la capacité d'épargne : un foyer
 *  qui perd son revenu paie toujours son crédit. */
export function decaissementsAnnuels(
  fiche: Record<string, unknown>, parametres: ParametresBilan,
): number {
  return chargesCourantesAnnuelles(fiche) + chargeEmpruntAnnuelle(fiche, parametres);
}

export function chargesRenseignees(
  fiche: Record<string, unknown>, parametres: ParametresBilan,
): boolean {
  if (mensualitesDeCreditAnnuelles(fiche, parametres)) return true;
  if (loyerResidencePrincipaleAnnuel(fiche) > 0) return true;
  if (autresChargesLignesAnnuelles(fiche) > 0) return true;
  if (chargesFiscalesCochees(fiche) > 0) return true;
  return [...CHARGES_COURANTES, "chargesEmprunt"].some((champ) => {
    if (champ === "impotRevenu") return estRenseigne(fiche[champ] as string | undefined);
    return troisCases(champ).some(
      (cle) => estRenseigne(fiche[cle] as string | undefined),
    );
  });
}

/** L'épargne de précaution SAISIE, aux trois cases, en plus de ce que les
 *  supports d'avant affectaient. Le tableau des supports a quitté l'écran ;
 *  ne lire que lui donnait « Affectée : 0 » à un foyer qui avait dit
 *  34 000. Même règle qu'au serveur (`bilan_precaution.precaution_declaree`). */
function precautionDeclaree(fiche: Record<string, unknown>): number {
  return troisCases("epargnePrecaution").reduce(
    (somme, cle) => somme + montantEnNombre(fiche[cle] as string | undefined), 0,
  );
}

export function synthesePrecaution(
  fiche: Record<string, unknown>, parametres: ParametresBilan,
): SynthesePrecaution {
  const saisis = ((fiche.liquiditesSupports as SupportLiquidite[]) ?? []).filter(Boolean);
  const supports = [...saisis, ...supportsProjetes(fiche, saisis)].map(detailSupport);
  const liquiditesTotales = supports.reduce((s, x) => s + x.soldeNombre, 0);
  const affectee = supports.reduce((s, x) => s + x.affecte, 0) + precautionDeclaree(fiche);

  const mode = (fiche.precautionCibleMode as "auto" | "manuelle") ?? "auto";
  /* La cible se compte sur TOUT ce qui sort, crédit compris ; les deux
     termes restent servis à part, parce qu'ils s'affichent à part (E4). */
  const chargesCourantes = chargesCourantesAnnuelles(fiche);
  const chargeEmprunt = chargeEmpruntAnnuelle(fiche, parametres);
  const charges = chargesCourantes + chargeEmprunt;
  const mois = parametres.precaution.mois_de_charges;
  const cibleAuto = (charges / 12) * mois;
  const manuelleSaisie = estRenseigne(fiche.precautionCibleManuelle as string | undefined);
  const cible = mode === "manuelle"
    ? montantEnNombre(fiche.precautionCibleManuelle as string | undefined)
    : cibleAuto;
  const cibleRenseignee = mode === "manuelle" ? manuelleSaisie : chargesRenseignees(fiche, parametres);

  /* NON RENSEIGNÉE n'est pas « insuffisante » : un dossier vide n'est pas un
     client en danger, c'est une fiche à compléter. */
  const statut = supports.length === 0 || !cibleRenseignee
    ? NON_RENSEIGNEE
    : statutPrecaution(affectee, cible, parametres);

  return {
    supports, liquiditesTotales, affectee, cible, cibleAuto, cibleMode: mode,
    cibleRenseignee, moisDeCharges: mois,
    chargesCourantesAnnuelles: chargesCourantes,
    chargeEmpruntAnnuelle: chargeEmprunt,
    loyerResidencePrincipaleAnnuel: loyerResidencePrincipaleAnnuel(fiche),
    decaissementsAnnuels: charges,
    ecart: affectee - cible,
    ecartPct: cible > 0 ? (affectee / cible) * 100 : null,
    statut,
    // Ce que la proposition doit viser, jamais le total.
    mobilisable: Math.max(liquiditesTotales - affectee, 0),
  };
}

/** L'épargne de précaution proposée en grisé : `mois` de revenus (6 par défaut, réglable), à partir des
 *  revenus nets annuels récurrents du foyer. Null sans revenu connu. */
export function precautionProposee(netAnnuelRecurrent: number, mois: number): number | null {
  if (netAnnuelRecurrent <= 0 || mois <= 0) return null;
  return Math.round((netAnnuelRecurrent / 12) * mois);
}
