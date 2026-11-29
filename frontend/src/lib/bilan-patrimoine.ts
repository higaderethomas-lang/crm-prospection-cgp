/**
 * LE PATRIMOINE PERSONNEL EN CINQ BLOCS : immobilier, disponibilités bancaires,
 * épargne investie, épargne retraite, placements alternatifs.
 *
 * Disponibilités, épargne, retraite et alternatifs restent des lignes de
 * `placementsFinanciers` : tous les lecteurs (bilan imprimé, adéquation, base
 * client) additionnent déjà leurs encours. Une ligne dit son bloc par `bloc`,
 * ou par son type sur une fiche d'avant : rien n'est réécrit à la lecture.
 *
 * Les types d'avant restent classés, jamais retirés d'une ligne qui les porte.
 * Jumelle côté serveur : `TYPES_DISPONIBILITES`, `services/bilan_precaution`.
 */
import { dateNaissanceIso } from "@/lib/date-locale";

export type BlocPlacement = "disponibilites" | "investie" | "retraite" | "alternatifs";

export const COMPTES_COURANTS = ["Compte courant", "Compte de dépôt / courant"];

/** Les types proposés à la saisie, dans l'ordre de chaque bloc. */
export const TYPES_PAR_BLOC: Record<BlocPlacement, string[]> = {
  /* Le compte à terme est dans la liste. « Autre » prend un libellé libre
     (`libelle`). */
  disponibilites: ["Compte courant", "Livret A", "LDDS", "LEP", "Compte sur livret", "PEL", "CEL", "Livret jeune", "CAT (compte à terme)", "Autre"],
  /* « Supports financiers » et sa liste. « Autre » est la saisie libre. */
  investie: ["Assurance-vie", "Compte-titres ordinaire (CTO)", "PEA", "PEA-PME", "Contrat de capitalisation", "PEE (plan d'épargne entreprise)", "Actions", "Obligations", "Autre"],
  retraite: ["PER individuel", "PERCO", "PERP", "Madelin", "Article 82", "Article 83 (PERO)"],
  alternatifs: ["Matières premières", "Crypto-actifs", "Objets d'art et de collection", "Autre actif"],
};

const TYPES_DISPONIBILITES_HERITES = ["Compte de dépôt / courant"];
const AUTRE_TYPE = "Autre";
const TYPES_RETRAITE_HERITES = ["PER"];

export function blocDuPlacement(p: { bloc?: BlocPlacement; type?: string }): BlocPlacement {
  if (p.bloc) return p.bloc;
  const type = p.type ?? "";
  /* « Autre » est aussi un type des supports financiers ; une ligne d'avant
     sans `bloc` qui le porte y reste (jumelle serveur : `bloc_du_placement`). */
  if ((type !== AUTRE_TYPE && TYPES_PAR_BLOC.disponibilites.includes(type)) || TYPES_DISPONIBILITES_HERITES.includes(type)) {
    return "disponibilites";
  }
  if (TYPES_PAR_BLOC.retraite.includes(type) || TYPES_RETRAITE_HERITES.includes(type)) return "retraite";
  if (TYPES_PAR_BLOC.alternatifs.includes(type)) return "alternatifs";
  return "investie";
}

/** Les types du menu d'une ligne : la valeur portée y reste toujours. */
export function typesProposes(bloc: BlocPlacement, courant: string): string[] {
  const liste = TYPES_PAR_BLOC[bloc];
  return courant && !liste.includes(courant) ? [...liste, courant] : liste;
}

/** LE patrimoine financier, une seule définition pour le bandeau, l'onglet
 *  Objectifs et les supports R1 : tout le patrimoine hors immobilier, placements
 *  alternatifs compris (sinon un Bitcoin de 15 000 € manquait au total) :
 *  disponibilités bancaires + supports financiers + épargne retraite +
 *  placements alternatifs. Les titres de sociétés restent au patrimoine
 *  professionnel. `liquiditesSaisies` : les cases d'avant, comptées dans
 *  les disponibilités. `part` pondère une ligne (vue d'une personne du foyer),
 *  1 par défaut.
 *  Jumelle serveur : `bilan_precaution.patrimoine_financier`. */
export const BLOCS_FINANCIERS: readonly BlocPlacement[] = ["disponibilites", "investie", "retraite", "alternatifs"];
export function patrimoineFinancier<P extends { bloc?: BlocPlacement; type?: string; encours?: string }>(
  placements: P[], liquiditesSaisies: number, enNombre: (montant: string) => number,
  part: (placement: P) => number = () => 1,
): number {
  return placements
    .filter((p) => BLOCS_FINANCIERS.includes(blocDuPlacement(p)))
    .reduce((total, p) => total + encoursDuPlacement(p, enNombre) * part(p), liquiditesSaisies);
}

/** La valeur d'un actif (valeur
 *  d'un bien, encours, valeur d'un titre) telle qu'elle compte dans un total.
 *  Un montant d'actif négatif n'a pas de sens (faute de frappe, donnée
 *  d'avant) : la ligne dit « - », le total ne le retranche pas, il vaut 0.
 *  Jumelle serveur : `bilan_precaution.valeur_d_actif`. */
export function valeurDActif(montant: string | undefined, enNombre: (montant: string) => number): number {
  return Math.max(enNombre(montant ?? ""), 0);
}

/** L'encours d'un placement tel qu'il compte : `valeurDActif`, sauf en
 *  disponibilités bancaires, où un négatif est un découvert : il se lit sur sa
 *  ligne et se déduit du total. Jumelle serveur :
 *  `bilan_precaution.encours_du_placement`. */
export function encoursDuPlacement(
  placement: { bloc?: BlocPlacement; type?: string; encours?: string },
  enNombre: (montant: string) => number,
): number {
  return blocDuPlacement(placement) === "disponibilites"
    ? enNombre(placement.encours ?? "") : valeurDActif(placement.encours, enNombre);
}

export interface PartPatrimoine { code: string; nom: string; valeur: number }

/** Des pourcentages entiers qui somment 100 (plus fort reste) : trois parts
 *  égales s'écriraient sinon 33 + 33 + 33 = 99 % sous un anneau plein. Jumelle de
 *  `rapports/formats.pourcentages_entiers`, mêmes départages (à reste égal, la
 *  première part). */
export function pourcentagesEntiers(valeurs: readonly number[]): number[] {
  const total = valeurs.reduce((somme, v) => somme + v, 0) || 1;
  const exacts = valeurs.map((v) => (v / total) * 100);
  const bas = exacts.map((x) => Math.trunc(x));
  const reste = 100 - bas.reduce((somme, b) => somme + b, 0);
  exacts.map((x, rang) => ({ rang, ecart: x - bas[rang] }))
    .sort((a, b) => b.ecart - a.ecart)
    .slice(0, Math.max(reste, 0))
    .forEach(({ rang }) => { bas[rang] += 1; });
  return bas;
}

/** La répartition par classe d'actifs, calculée. Les classes vides tombent. */
export function repartitionPatrimoine(
  placements: { bloc?: BlocPlacement; type?: string; encours?: string }[],
  liquiditesSaisies: number,
  immobilier: number,
  titresDeSocietes: number,
  enNombre: (montant: string) => number,
): PartPatrimoine[] {
  return classesDuPatrimoine(placements, liquiditesSaisies, immobilier, titresDeSocietes, enNombre)
    .filter((part) => part.valeur > 0);
}

/** Ce qu'une classe NÉGATIVE (des
 *  disponibilités à découvert) retire de la valeur nette. Hors de l'anneau,
 *  il compte dans les « Y € de crédits » de la synthèse : la valeur nette reste
 *  égale aux actifs moins ce qui est affiché. Mêmes arguments que
 *  `repartitionPatrimoine`. */
export function decouvertsDuPatrimoine(
  ...args: Parameters<typeof repartitionPatrimoine>
): number {
  return classesDuPatrimoine(...args).reduce((total, part) => total + Math.max(-part.valeur, 0), 0);
}

function classesDuPatrimoine(
  placements: { bloc?: BlocPlacement; type?: string; encours?: string }[],
  liquiditesSaisies: number,
  immobilier: number,
  titresDeSocietes: number,
  enNombre: (montant: string) => number,
): PartPatrimoine[] {
  const somme = (garde: (p: { bloc?: BlocPlacement; type?: string }) => boolean) =>
    // Même lecture que `patrimoineFinancier` (seul un découvert est négatif).
    placements.filter(garde).reduce((total, p) => total + encoursDuPlacement(p, enNombre), 0);
  /* Une seule classe pour tout le bloc
     « Disponibilités bancaires », comptes courants ET livrets, comme le total
     du bloc. Séparés, un livret ajouté partait dans une ligne « Épargne de
     précaution » et le sous-total des disponibilités restait figé. */
  return [
    { code: "comptes", nom: "Disponibilités bancaires", valeur: liquiditesSaisies + somme((p) => blocDuPlacement(p) === "disponibilites") },
    { code: "investie", nom: "Supports financiers", valeur: somme((p) => blocDuPlacement(p) === "investie") },
    { code: "retraite", nom: "Épargne retraite", valeur: somme((p) => blocDuPlacement(p) === "retraite") },
    { code: "immobilier", nom: "Immobilier", valeur: immobilier },
    { code: "alternatifs", nom: "Placements alternatifs", valeur: somme((p) => blocDuPlacement(p) === "alternatifs") },
    { code: "societes", nom: "Titres de sociétés", valeur: titresDeSocietes },
  ];
}

/** Les loyers annuels d'un bien : saisis à l'année, au mois sur une
 *  ancienne fiche. Jumelle de `bilan_revenus.loyer_annuel_du_bien`. */
export function loyerAnnuelDuBien(
  bien: { loyerAnnuel?: string; loyerMensuel?: string },
  enNombre: (montant: string) => number,
): number {
  const annuel = enNombre(bien.loyerAnnuel ?? "");
  return annuel > 0 ? annuel : enNombre(bien.loyerMensuel ?? "") * 12;
}

/* Les charges d'un bien ne se détaillent plus par
   nature. Ces clés d'avant restent stockées, lues seulement en reprise des
   charges déductibles. La taxe foncière n'en est pas : elle part sur la ligne
   « Taxes foncières » du foyer (`taxesFoncieresDuFoyer`) ; la compter ici aussi
   la doublerait dans les charges annuelles du foyer. */
type ChargesDAvant = {
  chargesCopropriete?: string; fraisGestion?: string; autresChargesBien?: string;
  /** Acceptée pour qu'un bien se passe tel quel, jamais lue ici. */
  taxeFonciere?: string;
};

/** La somme des charges détaillées d'avant (copropriété, gestion,
 *  assurance et autres), hors taxe foncière. Jumelle de
 *  `bilan_revenus.CHARGES_DETAILLEES_D_AVANT`. */
export function repriseChargesDeductibles(bien: ChargesDAvant, enNombre: (montant: string) => number): number {
  return [bien.chargesCopropriete, bien.fraisGestion, bien.autresChargesBien]
    .reduce((total, montant) => total + enNombre(String(montant ?? "")), 0);
}

/** Les charges annuelles saisies sur un bien
 *  loué, quel que soit le régime : la saisie fait foi (même « 0 ») ; vide, le
 *  détail d'avant est repris. Résidence principale : aucune. */
export function chargesSaisiesDuBien(
  bien: ChargesDAvant & { chargesDeductibles?: string; type?: string },
  enNombre: (montant: string) => number,
): number {
  if (bien.type === "Résidence principale") return 0;
  const saisie = String(bien.chargesDeductibles ?? "");
  if (saisie.trim() !== "") return enNombre(saisie);
  return repriseChargesDeductibles(bien, enNombre);
}

/** Ce qu'un bien coûte par an et qui remonte dans « Charges », en
 *  lecture : ses charges déductibles, au réel seulement. Résidence principale,
 *  micro ou régime non choisi : aucune (à l'abattement, les charges
 *  saisies ne servent qu'à la rentabilité). Jumelle de
 *  `bilan_revenus.charges_deductibles_du_bien`. */
export function chargesAnnuellesDuBien(
  bien: ChargesDAvant & { regimeFiscalLoyers?: string; chargesDeductibles?: string; type?: string },
  enNombre: (montant: string) => number,
): number {
  return bien.regimeFiscalLoyers === "reel" ? chargesSaisiesDuBien(bien, enNombre) : 0;
}

const CASES_TAXE_FONCIERE = ["taxeFoncierePersonne1", "taxeFoncierePersonne2", "taxeFonciere"] as const;

/** La ligne « Taxes foncières » des charges récurrentes, ses trois
 *  cases. Tant qu'aucune n'est saisie, elle reprend les taxes foncières
 *  d'avant, saisies sur chaque bien ; dès qu'une l'est, la saisie du foyer
 *  fait foi. Pour une fiche lue telle que stockée (bilan conservé) ; l'écran
 *  reçoit la reprise de `moderniserFiche`. Jumelle de
 *  `bilan_precaution.taxes_foncieres_annuelles`. */
export function taxesFoncieresDuFoyer(fiche: Record<string, unknown>, enNombre: (montant: string) => number): number {
  const texte = (valeur: unknown) => (typeof valeur === "string" || typeof valeur === "number" ? String(valeur) : "");
  if (CASES_TAXE_FONCIERE.some((cle) => texte(fiche[cle]).trim() !== "")) {
    return CASES_TAXE_FONCIERE.reduce((total, cle) => total + enNombre(texte(fiche[cle])), 0);
  }
  const biens = Array.isArray(fiche.biensImmobiliers) ? (fiche.biensImmobiliers as Record<string, unknown>[]) : [];
  return biens.reduce((total, bien) => total + enNombre(texte(bien?.taxeFonciere)), 0);
}

/* --- La détention d'un bien ------------------------------------------------
 * Savoir à qui appartient réellement le bien : chaque détenteur se choisit
 * parmi les personnes et les sociétés du foyer (`ref`), jamais en texte libre
 * sans lien. `nom` reste écrit pour l'affichage et les fiches d'avant. */

type DroitDetenu = "nue_propriete" | "usufruit";

export type DetenteurBien = {
  nom: string;
  part: string;
  /** Ce que le détenteur désigne dans le foyer : une pastille d'attribution
   *  (`personne1`, `personne:<uuid>`) ou `societe:<id>`. Absent : saisie libre. */
  ref?: string;
  /** En démembrement : le droit que porte ce détenteur. */
  droit?: DroitDetenu;
};

const LIBELLE_DROIT: Record<DroitDetenu, string> = {
  nue_propriete: "nue-propriété", usufruit: "usufruit",
};

/* À la française, au centième (« 66,8 % » et non « 66.8 % »). */
const arrondi = (n: number) => String(Math.round(n * 100) / 100).replace(".", ",");
/* La tolérance d'un centième, sans l'erreur d'arrondi des flottants :
   33,33 x 3 fait 99,99000000000001, hors de 0,01 sans cette marge. */
const horsDeCent = (total: number) => Math.abs(total - 100) > 0.01 + 1e-9;

/**
 * Ce qui cloche dans les parts d'un bien, ou null quand tout tient. Hors
 * démembrement, les parts font 100 % ; en démembrement, chaque droit fait 100 %
 * de son côté. Rien n'est refusé : le CGP voit l'écart et décide.
 */
export function controleParts(
  mode: string | undefined,
  detenteurs: DetenteurBien[],
  enNombre: (montant: string) => number,
): string | null {
  if (detenteurs.length === 0) return null;
  if (mode === "nue_propriete" || mode === "usufruit") {
    if (detenteurs.some((d) => !d.droit)) {
      return "Précisez le droit (nue-propriété ou usufruit) de chaque détenteur.";
    }
    for (const droit of ["nue_propriete", "usufruit"] as const) {
      const lignes = detenteurs.filter((d) => d.droit === droit);
      if (lignes.length === 0) continue;
      const total = lignes.reduce((somme, d) => somme + enNombre(d.part), 0);
      if (horsDeCent(total)) {
        return `Les parts en ${LIBELLE_DROIT[droit]} font ${arrondi(total)} %, il en faut 100 %.`;
      }
    }
    return null;
  }
  const total = detenteurs.reduce((somme, d) => somme + enNombre(d.part), 0);
  return horsDeCent(total)
    ? `Les parts font ${arrondi(total)} %, il en faut 100 %.`
    : null;
}

/** Les années et mois PLEINS depuis l'acquisition ; null si la date est
 *  illisible ou à venir : une durée inventée ferait mentir la plus-value. */
export function dureeDetention(
  dateAcquisition: string | undefined, aujourdhui: Date,
): { annees: number; mois: number } | null {
  const iso = dateNaissanceIso(dateAcquisition ?? "");
  if (!iso) return null;
  const [annee, mois, jour] = iso.split("-").map(Number);
  let total = (aujourdhui.getFullYear() - annee) * 12 + (aujourdhui.getMonth() + 1 - mois);
  if (aujourdhui.getDate() < jour) total -= 1;
  if (total < 0) return null;
  return { annees: Math.floor(total / 12), mois: total % 12 };
}

/** « 8 ans et 3 mois », « 1 an », « 11 mois ». */
export function libelleDuree({ annees, mois }: { annees: number; mois: number }): string {
  const a = annees > 0 ? `${annees} ${annees > 1 ? "ans" : "an"}` : "";
  const m = mois > 0 ? `${mois} mois` : "";
  return a && m ? `${a} et ${m}` : a || m || "0 mois";
}

/** La plus-value latente brute : valeur à date moins prix d'achat. Ni frais ni
 *  travaux ni fiscalité de cession : c'est l'ordre de grandeur de la
 *  conversation, pas un calcul d'impôt. Null sans l'un des deux montants. */
export function plusValueLatente(
  prixAchat: string | undefined, valeur: string | undefined,
  enNombre: (montant: string) => number,
): { montant: number; pct: number } | null {
  const prix = enNombre(prixAchat ?? "");
  const actuelle = enNombre(valeur ?? "");
  if (prix <= 0 || actuelle <= 0) return null;
  const montant = actuelle - prix;
  return { montant, pct: (montant / prix) * 100 };
}

/* Pas de « Part en fonds euros » à l'écran ; la répartition se dit dans la
   note du support. `partFondsEuros` reste
   stocké, sans lecture. */

type BienRentable = ChargesDAvant & {
  prixAchat?: string; loyerAnnuel?: string; loyerMensuel?: string;
  regimeFiscalLoyers?: string; chargesDeductibles?: string;
};

/** La rentabilité BRUTE d'un bien, loyers
 *  annuels / prix d'achat, en %. Le prix exclut frais de notaire et travaux.
 *  Nulle sans prix d'achat ni loyer. */
export function rentabiliteBrute(bien: BienRentable, enNombre: (montant: string) => number): number | null {
  const prix = enNombre(bien.prixAchat ?? "");
  const loyers = loyerAnnuelDuBien(bien, enNombre);
  if (prix <= 0 || loyers <= 0) return null;
  return (loyers / prix) * 100;
}

/** La rentabilité SEMI-NETTE, (loyers annuels - charges - taxe
 *  foncière) / prix d'achat hors frais de notaire et travaux, en %. Sans
 *  crédit ni impôt sur le revenu. Avec les charges annuelles saisies sur le
 *  bien. La taxe foncière du bien se retire aussi (même si elle s'affiche sur
 *  la ligne du foyer, sinon la rentabilité gagnait TF / prix), et la formule ne
 *  dépend pas du régime d'imposition : elle se dit régime choisi ou non. Nulle
 *  sans prix d'achat ni loyer. */
export function rentabiliteSemiNette(bien: BienRentable, enNombre: (montant: string) => number): number | null {
  const prix = enNombre(bien.prixAchat ?? "");
  const loyers = loyerAnnuelDuBien(bien, enNombre);
  if (prix <= 0 || loyers <= 0) return null;
  const taxeFonciere = enNombre(String(bien.taxeFonciere ?? ""));
  return ((loyers - chargesSaisiesDuBien(bien, enNombre) - taxeFonciere) / prix) * 100;
}

export type AbattementsMicro = { foncier: number; bic: number };

/** Les abattements micro en pour cent, lus dans les
 *  paramètres du bilan (`revenus.micro_foncier`, `revenus.micro_bic_service`),
 *  comme le bloc « Revenus ». Figés à 30 et 50, un millésime neuf ou un réglage
 *  ne les aurait pas suivis. */
export function abattementsMicro(parametres: { revenus: Record<string, unknown> }): AbattementsMicro {
  const pct = (cle: string) => Number((parametres.revenus[cle] as { abattement_pct?: number } | undefined)?.abattement_pct);
  return { foncier: pct("micro_foncier"), bic: pct("micro_bic_service") };
}

/** Le revenu imposable d'un bien loué. Micro : loyers moins
 *  l'abattement des paramètres (foncier, BIC). Réel : loyers moins les charges
 *  déductibles (reprise du détail d'avant comprise). Nul tant que le
 *  régime n'est pas choisi. */
export function revenuImposableDuBien(
  bien: ChargesDAvant & {
    loyerAnnuel?: string; loyerMensuel?: string; regimeLocatif?: string;
    regimeFiscalLoyers?: string; chargesDeductibles?: string;
  },
  enNombre: (montant: string) => number,
  abattements: AbattementsMicro,
): number | null {
  const loyers = loyerAnnuelDuBien(bien, enNombre);
  if (loyers <= 0) return null;
  if (bien.regimeFiscalLoyers === "micro") {
    const taux = bien.regimeLocatif === "bic" ? abattements.bic : abattements.foncier;
    return loyers * (1 - taux / 100);
  }
  if (bien.regimeFiscalLoyers === "reel") return Math.max(loyers - chargesAnnuellesDuBien(bien, enNombre), 0);
  return null;
}
