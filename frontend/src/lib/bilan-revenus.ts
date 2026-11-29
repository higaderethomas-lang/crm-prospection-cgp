/**
 * Les REVENUS du foyer par catégorie fiscale, côté écran (bloc 9.3).
 *
 * Traitements et salaires, BNC ou BIC : la catégorie décide de la fiscalité, des leviers
 * d'optimisation, des produits éligibles et du discours du conseiller.
 *
 * POURQUOI CE MODULE EXISTE, alors que le serveur sait déjà calculer
 * (`app/services/bilan_revenus.py`) : la saisie est un TABLEAU qu'on remplit
 * ligne à ligne devant le client, et les totaux doivent suivre la frappe.
 * Un aller-retour par caractère serait injouable en rendez-vous.
 *
 * CE QUI GARANTIT QUE LES DEUX DISENT LA MÊME CHOSE : les taux ne sont pas
 * ici (ils viennent de `GET /referentiel/bilan`, un seul jeu pour tout le
 * monde), et les formules sont verrouillées des deux côtés par le même
 * corpus de cas, `tools/cas_reference_bilan.json`. Une règle qui change se
 * change dans le corpus d'abord.
 */
import { chargesSaisiesDuBien, loyerAnnuelDuBien } from "@/lib/bilan-patrimoine";
import { montantEnNombre } from "@/lib/formats";

export type TitulaireRevenu = "personne1" | "personne2" | "foyer";

const TITULAIRES: readonly string[] = ["personne1", "personne2", "foyer"];

/** Le titulaire d'une ligne tel qu'il compte. Hors des
 *  trois (vide, `personne:<uuid>` écrit par un PUT ; l'écran n'en écrit pas) :
 *  le foyer, comme au serveur et à l'imprimé (`bilan_revenus.detail_ligne`). */
export function titulaireDuRevenu(titulaire: unknown): TitulaireRevenu {
  return TITULAIRES.includes(titulaire as string) ? (titulaire as TitulaireRevenu) : "foyer";
}
export type OrigineRevenu = "saisie" | "patrimoine_pro" | "bien_locatif" | "historique";

/** Une ligne telle qu'elle est STOCKÉE dans le JSONB. Tout est
 *  texte : c'est ce que le champ de saisie produit, et le bilan n'a aucun
 *  champ bloquant. */
export interface LigneRevenu {
  id: string;
  titulaire: TitulaireRevenu;
  categorie: string;
  regime?: string | null;
  sous_type?: string | null;
  libelle?: string;
  montant_brut?: string;
  montant_net?: string;
  montant_imposable?: string;
  periodicite?: string;
  recurrent?: boolean;
  abattement?: string;
  frais_reels?: string;
  part_variable?: string;
  /** Éteint la ligne dérivée de cette source : le conseiller reprend la
   *  main sans perdre les autres remontées automatiques. */
  remplace?: string;
  /** Servi par le calcul, jamais stocké sur une ligne saisie. */
  origine?: OrigineRevenu;
  source?: string;
}

interface CategorieRevenu {
  code: string;
  libelle: string;
  regimes: { code: string; libelle: string }[];
  sous_types: { code: string; libelle: string }[];
  abattements: string[];
  locative: boolean;
  recurrente: boolean;
}

export interface ReferentielBilan {
  /** Le vocabulaire fermé des liquidités : types de support et
   *  disponibilités. L'écran les pose, il ne les redéclare pas. */
  liquidites?: {
    types_support: { code: string; libelle: string }[];
    disponibilites: { code: string; libelle: string }[];
    statuts: { code: string; libelle: string }[];
  };
  /** Le vocabulaire fermé de la retraite. */
  retraite?: {
    regimes: { code: string; libelle: string }[];
    types_produit: { code: string; libelle: string }[];
    compartiments: { code: string; libelle: string }[];
    modes_gestion: { code: string; libelle: string }[];
    sorties: { code: string; libelle: string }[];
    sources: { code: string; libelle: string }[];
  };
  /** Le vocabulaire fermé des crédits. */
  credits?: {
    types: { code: string; libelle: string; immobilier: boolean }[];
    natures: { code: string; libelle: string }[];
    types_taux: { code: string; libelle: string }[];
    periodicites: { code: string; libelle: string; echeances_par_an: number }[];
    garanties: { code: string; libelle: string }[];
    garanties_assurance: { code: string; libelle: string }[];
    titulaires: { code: string; libelle: string }[];
  };
  revenus: {
    categories: CategorieRevenu[];
    titulaires: TitulaireRevenu[];
    periodicites: { code: string; libelle: string; occurrences: number }[];
  };
  parametres: ParametresBilan;
  /* `defaut` est la valeur du MODULE, pas celle du cabinet : c'est là qu'on
     retombe en vidant le champ dans l'écran de réglage. */
  hypotheses: {
    cle: string; libelle: string; valeur: unknown; defaut: unknown;
    /** Bornes du PUT, `max` nul = sans plafond. Optionnelles
     *  côté type : les doubles de test les omettent. */
    min?: number; max?: number | null;
  }[];
  /** Titulaire ou pilotage de la conformité du cabinet ; optionnel : les
   *  écrans de fiche ne le lisent pas. */
  modifiable?: boolean;
  /** Le cabinet réglé, nul sans rattachement ; optionnel pour la
   *  même raison que `modifiable`. */
  cabinet_nom?: string | null;
}

export interface BaremeAbattement {
  abattement_pct: number;
  plancher_euros?: number;
  plafond_euros?: number;
}

/** Une tranche du barème progressif de l'impôt sur le revenu :
 *  `jusqu_a_euros` nul pour la dernière tranche, sans plafond. */
export interface TrancheBaremeIR {
  jusqu_a_euros: number | null;
  taux_pct: number;
}

export interface ParametresBilan {
  millesime: number;
  precaution: { mois_de_charges: number; seuil_excedent_pct: number };
  endettement: {
    seuil_max_pct: number;
    ponderation_locative_pct: number;
    ecart_crd_alerte_pct: number;
    /** Taux de référence des projections d'emprunt (réglables). */
    taux_reference_20_ans_pct?: number;
    taux_reference_25_ans_pct?: number;
  };
  retraite: Record<string, number>;
  revenus: Record<string, BaremeAbattement | number | TrancheBaremeIR[]>;
}

export const TRAITEMENTS_SALAIRES = "traitements_salaires";
export const BNC = "bnc";
export const BIC = "bic";
export const BA = "ba";
export const FONCIERS = "fonciers";
export const RCM_DIVIDENDES = "rcm_dividendes";
export const REMUNERATION_GERANCE = "remuneration_gerance";
export const PENSIONS_RETRAITES = "pensions_retraites";
export const PLUS_VALUES = "plus_values";
const EXCEPTIONNELS = "exceptionnels";

export const RCM_INTERETS = "rcm_interets";
export const LOCATION_MEUBLES = "location_meubles";
export const RACHATS_ASSURANCE_VIE = "rachats_assurance_vie";
const DONS_RECUS = "dons_recus";
export const PRESTATIONS_SOCIALES = "prestations_sociales";
const BOURSES = "bourses";

/** Pas un euro d'impôt sur une allocation, une bourse ou un don reçu, sauf
 *  montant imposable saisi à la main. Jumelle de
 *  `services/bilan_revenus.CATEGORIES_NON_IMPOSABLES` (l'écran et le bilan
 *  imprimé disent la même chose). */
const CATEGORIES_NON_IMPOSABLES = [PRESTATIONS_SOCIALES, BOURSES, DONS_RECUS];

const NON_RECURRENTES = [
  PLUS_VALUES, EXCEPTIONNELS, RACHATS_ASSURANCE_VIE, DONS_RECUS,
];
const LOCATIVES = [FONCIERS];

/* --- Du BRUT au NET, quand le net n'est pas déclaré ---------------------
 *
 * 45 000 bruts annuels en traitements et salaires ne font pas 45 000 nets :
 * un net non saisi ne se recopie pas du brut. Un
 * salaire brut lu comme un net gonfle le revenu du ménage de près d'un
 * quart, et avec lui la capacité d'épargne et le taux d'endettement.
 *
 * MIROIR EXACT de `services/bilan_revenus.TAUX_NET_PAR_CATEGORIE` : les deux
 * côtés calculent le même chiffre, l'écran sans attendre le serveur. Une
 * table qui divergerait ferait clignoter le montant entre deux valeurs.
 *
 * CE QUI N'EST PAS ESTIMÉ, ET C'EST DÉLIBÉRÉ : les revenus de TNS (BNC, BIC,
 * BA, rémunération de gérance). Leurs cotisations varient du simple au
 * double, et le « brut » qu'un client annonce est souvent DÉJÀ net de
 * charges : un taux unique y produirait un second chiffre faux, moins
 * visible que l'égalité. */
const TAUX_NET_PAR_CATEGORIE: Record<string, string> = {
  [TRAITEMENTS_SALAIRES]: "cotisations_salariales_pct",
  [PENSIONS_RETRAITES]: "prelevements_pensions_pct",
  /* Les fonciers n'en ont plus : le net d'une ligne
     foncière est le revenu avant impôt, comme le loyer remonté d'un
     bien ; il ne retire plus les 17,2 % de prélèvements sociaux. */
  [RCM_DIVIDENDES]: "prelevements_sociaux_pct",
  [RCM_INTERETS]: "prelevements_sociaux_pct",
  [PLUS_VALUES]: "prelevements_sociaux_pct",
  [LOCATION_MEUBLES]: "prelevements_sociaux_pct",
};

/** Le net que ce brut laisse, à défaut de net déclaré. Rend le brut tel quel
 *  quand la catégorie n'a pas de taux : mieux vaut une égalité visible qu'un
 *  chiffre inventé. Seule la base de l'imposable estimé le lit
 *  (`baseDeDepart`) : il ne compte pas comme revenu net (`netDuRevenu`). */
export function netEstimeDepuisBrut(
  brut: number, categorie: string, parametres: ParametresBilan,
): number {
  const cle = TAUX_NET_PAR_CATEGORIE[categorie];
  if (!cle) return brut;
  const valeur = parametres.revenus?.[cle];
  const taux = typeof valeur === "number" ? valeur : 0;
  if (taux <= 0 || taux >= 100) return brut;
  return brut * (1 - taux / 100);
}

/** Un montant est SAISI, même à zéro : « 0 » est une réponse, un champ vide
 *  n'en est pas une, et la complétude du bilan se lit sur cette
 *  différence. */
/** Revenus de capitaux mobiliers et
 *  plus-values mobilières au PFU (31,4 %) par défaut ; l'option pour le barème
 *  appartient au foyer, elle ne se présume pas. La catégorie « plus-values » ne
 *  distingue pas mobilière et immobilière : elle se lit mobilière. Un rachat
 *  d'assurance-vie aussi, hors barème (seuls ses produits sont imposables,
 *  au prélèvement forfaitaire par défaut) ; il ne compte pas en entier au
 *  barème. Jumelle de
 *  `services/bilan_fiscalite.CATEGORIES_PFU_PAR_DEFAUT`. */
export const CATEGORIES_PFU_PAR_DEFAUT: ReadonlySet<string> = new Set([
  RCM_DIVIDENDES, RCM_INTERETS, PLUS_VALUES, RACHATS_ASSURANCE_VIE,
]);

/** Le seuil du micro-foncier (CGI art. 32), apprécié sur le foyer. */
const SEUIL_MICRO_FONCIER = 15000;
/** Le seuil du micro-BIC des services, celui d'une location meublée. */
const SEUIL_MICRO_BIC_SERVICES = 77700;

/** LE RÉGIME PAR DÉFAUT d'une ligne saisie : le régime micro sous son seuil, le
 *  réel au-dessus. Il ne se demande pas (une seule donnée par revenu), et
 *  sans lui aucun abattement ne s'appliquerait. Une estimation :
 *  le conseiller précise l'imposition réelle dans « Fiscalité ». Seuils des
 *  revenus 2025 (aide-mémoire DGFiP, brochure IR 2026) : BIC de vente à
 *  188 700 €, services 77 700,
 *  BNC 77 700, BA 120 000. Un foncier est revu sur le foyer
 *  (`lignesDuBilan`).
 *  Limite connue : seuils 2026 en dur, à déplacer dans le référentiel du bilan. */
export function regimeParDefaut(categorie: string, montant: number, sousType?: string | null): string | null {
  const micro: Record<string, [string, number]> = {
    [BNC]: ["micro_bnc", 77700],
    [BIC]: ["micro_bic", sousType === "vente" ? 188700 : SEUIL_MICRO_BIC_SERVICES],
    [BA]: ["micro_ba", 120000], [FONCIERS]: ["micro_foncier", SEUIL_MICRO_FONCIER],
  };
  if (CATEGORIES_PFU_PAR_DEFAUT.has(categorie)) return "pfu";
  const regle = micro[categorie];
  if (!regle) return null;
  return montant <= regle[1] ? regle[0] : "reel";
}

/** Un montant SAISI, même à zéro. Un nombre stocké (import, script) en est
 *  un, comme au serveur (`montants.est_renseigne`) : l'écran et l'imprimé le
 *  comptent pareil. */
export function estRenseigne(valeur: string | number | undefined | null): boolean {
  if (typeof valeur === "number") return Number.isFinite(valeur);
  return typeof valeur === "string" && valeur.trim() !== "";
}

function borner(base: number, bareme: BaremeAbattement): number {
  if (base <= 0) return 0;
  let montant = (base * bareme.abattement_pct) / 100;
  if (bareme.plancher_euros) montant = Math.max(montant, Math.min(bareme.plancher_euros, base));
  if (bareme.plafond_euros) montant = Math.min(montant, bareme.plafond_euros);
  return Math.min(montant, base);
}

/** Le barème micro qui s'applique, ou null si le régime n'est pas un micro
 *  (au réel, ce sont les frais réels qui se déduisent, hors de ce bilan). */
function cleMicro(ligne: LigneRevenu): string | null {
  const { categorie, regime } = ligne;
  // Droits d'auteur en BNC (CGI art. 92, 102 ter) : micro-BNC ; location de
  // biens meubles = BIC de services (CGI art. 50-0) : micro-BIC à 50 %.
  // Jumelle de `_cle_micro`. Au forfait,
  // les droits d'auteur suivent les salaires (base nette, 10 %).
  if (categorie === "droits_auteur" && ligne.abattement === "forfaitaire") return null;
  if ((categorie === BNC || categorie === "droits_auteur") && regime === "micro_bnc") return "micro_bnc";
  if (categorie === "location_meubles" && regime === "micro_bic") return "micro_bic_service";
  if (categorie === BA && regime === "micro_ba") return "micro_ba";
  if (categorie === FONCIERS && regime === "micro_foncier") return "micro_foncier";
  if (categorie === RCM_DIVIDENDES && regime === "bareme") return "dividendes_bareme";
  if (categorie === BIC && regime === "micro_bic") {
    if (ligne.sous_type === "vente") return "micro_bic_vente";
    if (ligne.sous_type === "tourisme_classe") return "micro_bic_tourisme_classe";
    return "micro_bic_service";
  }
  return null;
}

export interface CalculAbattement {
  methode: "forfaitaire" | "micro" | "frais_reels" | "aucun";
  taux_pct: number | null;
  montant: number;
  base_imposable: number;
}

/* LA BASE DE L'ABATTEMENT, miroir de
 * `services/bilan_revenus.base_de_depart` : le brut pour un micro, le net
 * (déclaré, sinon estimé) pour un salaire ou une pension, le net déclaré
 * pour un bénéfice au réel. Toujours le brut, un salaire de 65 000 EUR brut
 * et 50 700 net sortait 58 500 imposables : plus que le net perçu. */
const APRES_CHARGES = [
  TRAITEMENTS_SALAIRES, REMUNERATION_GERANCE, PENSIONS_RETRAITES, "pension_alimentaire",
];
const BENEFICE_AU_REEL = [BNC, BIC, BA, LOCATION_MEUBLES, "droits_auteur"];

function baseDeDepart(ligne: LigneRevenu, parametres: ParametresBilan): number {
  const brut = montantEnNombre(ligne.montant_brut);
  const netSaisi = estRenseigne(ligne.montant_net);
  const net = montantEnNombre(ligne.montant_net);
  if (cleMicro(ligne) === null) {
    if (
      APRES_CHARGES.includes(ligne.categorie)
      || (ligne.categorie === "droits_auteur" && ligne.abattement === "forfaitaire")
    ) {
      return netSaisi ? net : netEstimeDepuisBrut(brut, ligne.categorie, parametres);
    }
    if (
      BENEFICE_AU_REEL.includes(ligne.categorie) && netSaisi
      && !(ligne.regime ?? "").startsWith("micro")
    ) return net;
  }
  return brut || net;
}

/** MÊME RÈGLE QU'AU SERVEUR (`services/bilan_revenus.abattement`), pinnée
 *  par `tools/cas_reference_bilan.json`. */
export function abattement(ligne: LigneRevenu, parametres: ParametresBilan): CalculAbattement {
  const reference = baseDeDepart(ligne, parametres);
  const mode = ligne.abattement || "auto";
  if (mode === "frais_reels") {
    // Des frais négatifs saisis ne grossissent pas l'imposable.
    const frais = Math.max(Math.min(montantEnNombre(ligne.frais_reels), reference), 0);
    return {
      methode: "frais_reels", taux_pct: null,
      montant: frais, base_imposable: Math.max(reference - frais, 0),
    };
  }
  if (mode === "aucun") {
    return { methode: "aucun", taux_pct: null, montant: 0, base_imposable: reference };
  }
  /* La pension alimentaire REÇUE porte l'abattement des pensions, des droits
     d'auteur au forfait celui des salaires : jumelle du serveur, qui les
     abattait déjà quand l'écran les laissait imposables à 100 %. */
  const forfait = forfaitDeDixPourCent(ligne);
  const bareme = (() => {
    if (forfait) return parametres.revenus[forfait] as BaremeAbattement;
    const cle = cleMicro(ligne);
    return cle ? (parametres.revenus[cle] as BaremeAbattement | undefined) : undefined;
  })();
  if (!bareme) {
    return { methode: "aucun", taux_pct: null, montant: 0, base_imposable: reference };
  }
  const montant = borner(reference, bareme);
  const forfaitaire = forfait !== null;
  return {
    methode: forfaitaire ? "forfaitaire" : "micro",
    taux_pct: bareme.abattement_pct,
    montant,
    base_imposable: Math.max(reference - montant, 0),
  };
}

/* --- Les abattements de 10 %, bornés sur le FOYER -------------------------
 *
 * Jumelle de `services/bilan_revenus.abattements_du_foyer`. Bornés à chaque
 * ligne, un retraité qui touche deux pensions aurait deux plafonds.
 * Salaires : plancher et plafond par titulaire. Pensions : plancher
 * par pensionné, plafond par foyer (art. 158, 5-a). Réparti au prorata.
 * Des salaires rattachés au « foyer » (fiches anciennes, attribution non
 * résolue) sont ceux de deux déclarants : deux plafonds (2 x 14 555 €),
 * seulement pour un couple soumis à imposition commune (`couple`, lu par
 * `foyerADeuxParts` sur la situation) ; une personne seule, ou une situation
 * non saisie, garde un seul plafond. */

type ForfaitDeDixPourCent = "traitements_salaires" | "pensions_retraites";

function forfaitDeDixPourCent(ligne: LigneRevenu): ForfaitDeDixPourCent | null {
  const mode = ligne.abattement || "auto";
  if (mode === "frais_reels" || mode === "aucun") return null;
  if (
    ligne.categorie === TRAITEMENTS_SALAIRES || ligne.categorie === REMUNERATION_GERANCE
    || (ligne.categorie === "droits_auteur" && mode === "forfaitaire")
  ) return "traitements_salaires";
  if (ligne.categorie === PENSIONS_RETRAITES || ligne.categorie === "pension_alimentaire") {
    return "pensions_retraites";
  }
  return null;
}

export function abattementsDuFoyer(
  lignes: LigneRevenu[], parametres: ParametresBilan, couple = false,
): CalculAbattement[] {
  const calculs = lignes.map((ligne) => abattement(ligne, parametres));
  for (const cle of ["traitements_salaires", "pensions_retraites"] as const) {
    const bareme = parametres.revenus[cle] as BaremeAbattement | undefined;
    const rangs = lignes.flatMap((ligne, i) => (forfaitDeDixPourCent(ligne) === cle ? [i] : []));
    if (!bareme || rangs.length === 0) continue;
    const bases = new Map(rangs.map((i) => [i, baseDeDepart(lignes[i], parametres)]));
    const parTitulaire = new Map<string, number[]>();
    for (const i of rangs) {
      const t = lignes[i].titulaire;
      const titulaire = t === "personne1" || t === "personne2" ? t : "foyer";
      parTitulaire.set(titulaire, [...(parTitulaire.get(titulaire) ?? []), i]);
    }
    // Le plafond des pensions se pose APRÈS le plancher de chacun.
    const baremeTitulaire = cle === "traitements_salaires"
      ? bareme : { ...bareme, plafond_euros: undefined };
    const groupes = [...parTitulaire.entries()].map(([titulaire, membres]) => {
      const base = membres.reduce((s, i) => s + (bases.get(i) ?? 0), 0);
      const deuxDeclarants = couple && titulaire === "foyer" && cle === "traitements_salaires" && bareme.plafond_euros;
      const borne = deuxDeclarants ? { ...bareme, plafond_euros: 2 * bareme.plafond_euros! } : baremeTitulaire;
      return { membres, base, montant: borner(base, borne) };
    });
    const total = groupes.reduce((s, g) => s + g.montant, 0);
    const facteur = cle === "pensions_retraites" && bareme.plafond_euros
      && total > bareme.plafond_euros ? bareme.plafond_euros / total : 1;
    for (const { membres, base, montant } of groupes) {
      for (const i of membres) {
        const baseLigne = bases.get(i) ?? 0;
        const part = base > 0 ? (montant * facteur * baseLigne) / base : 0;
        calculs[i] = { ...calculs[i], montant: part, base_imposable: Math.max(baseLigne - part, 0) };
      }
    }
  }
  return calculs;
}

export interface DetailRevenu {
  ligne: LigneRevenu;
  brut: number;
  net: number;
  netEstime: boolean;
  imposable: number;
  imposableEstime: boolean;
  abattement: CalculAbattement;
  recurrent: boolean;
  locative: boolean;
}

/** LE NET AVANT IMPÔT ET AVANT ABATTEMENT
 *  d'une ligne, la seule règle que lisent la colonne et l'en-tête de
 *  « Revenus », les « Revenus du foyer » de « Fiscalité » et le bilan
 *  imprimé. Le net saisi fait foi. Un loyer remonté d'un bien : ses loyers
 *  BRUTS, au micro comme au réel (10 000 de loyers se lisent 10 000, pas
 *  5 000). Les frais réels du bien, comme l'abattement du micro, ne jouent
 *  que sur l'imposable (`calcul.base_imposable`).
 *
 *  Sinon : 0, marqué estimé. Le net qu'une ligne ancienne tirait de son seul
 *  brut (`netEstimeDepuisBrut`) ne compte nulle part : ni l'en-tête de
 *  « Revenus », ni les « Revenus du foyer », ni le net récurrent
 *  (endettement, précaution, revenus à la retraite, constats), ni
 *  l'imprimé ; un tiret des deux côtés. L'imposable estimé, lui,
 *  part encore du brut (`baseDeDepart`). Jumelle de
 *  `services/bilan_revenus.net_du_revenu`. */
function netDuRevenu(
  ligne: LigneRevenu, _parametres: ParametresBilan, _calcul: CalculAbattement,
): { net: number; estime: boolean } {
  if (estRenseigne(ligne.montant_net)) return { net: montantEnNombre(ligne.montant_net), estime: false };
  if (ligne.origine === "bien_locatif") return { net: montantEnNombre(ligne.montant_brut), estime: false };
  return { net: 0, estime: true };
}

/** Le net non saisi vaut zéro, marqué estimé (`netDuRevenu`) : l'écran en fait
 *  un tiret. `calcul` : l'abattement déjà borné sur le foyer
 *  (`abattementsDuFoyer`), sinon celui de la ligne seule. */
export function detailLigne(
  ligne: LigneRevenu, parametres: ParametresBilan, calcul = abattement(ligne, parametres),
): DetailRevenu {
  const brut = montantEnNombre(ligne.montant_brut);
  const { net, estime } = netDuRevenu(ligne, parametres, calcul);
  const imposableSaisi = estRenseigne(ligne.montant_imposable);
  return {
    ligne,
    brut,
    net,
    netEstime: estime,
    /* Jamais négatif, saisi ou calculé (loyer saisi
       à -37 147 sans régime, imposable saisi à la main négatif) : le total du
       foyer et son détail ne descendent pas sous 0. Un déficit ne s'impute
       pas sur les autres revenus, comme le déficit foncier (borné à 0).
       Jumelle de `bilan_revenus.detail_ligne`. */
    imposable: Math.max(imposableSaisi
      ? montantEnNombre(ligne.montant_imposable)
      : CATEGORIES_NON_IMPOSABLES.includes(ligne.categorie) ? 0 : calcul.base_imposable, 0),
    imposableEstime: !imposableSaisi,
    abattement: calcul,
    recurrent: (ligne.recurrent ?? true) && !NON_RECURRENTES.includes(ligne.categorie),
    /* Un loyer meublé remonte en BIC : il reste un revenu locatif, retenu à 70 %
       par la méthode bancaire. */
    locative: LOCATIVES.includes(ligne.categorie) || ligne.origine === "bien_locatif",
  };
}

/* Plus d'impôt estimé à 1 part dans la synthèse :
   aucun écran ne le lisait, et un impôt recalculé risque d'être faux devant
   le client. L'impôt se reprend de l'avis d'imposition. */
export interface SyntheseRevenus {
  details: DetailRevenu[];
  parCategorie: Record<string, { brut: number; net: number; imposable: number }>;
  parTitulaire: Record<string, { brut: number; net: number; imposable: number }>;
  foyer: { brut: number; net: number; imposable: number };
  netRecurrent: number;
  netLocatif: number;
  /** Les loyers BRUTS récurrents, que la méthode
   *  bancaire retient à 70 % (`syntheseCredits`). Le brut saisi, sinon le net
   *  (la saisie courante ne garde que lui). Le net affiché du foyer ne change pas. */
  brutLocatif: number;
}

const vide = () => ({ brut: 0, net: 0, imposable: 0 });

/** `couple` : le foyer fiscal commun (`foyerADeuxParts`), pour les salaires
 *  rattachés au « foyer ». */
export function synthese(lignes: LigneRevenu[], parametres: ParametresBilan, couple = false): SyntheseRevenus {
  const calculs = abattementsDuFoyer(lignes, parametres, couple);
  const details = lignes.map((l, i) => detailLigne(l, parametres, calculs[i]));
  const parCategorie: SyntheseRevenus["parCategorie"] = {};
  const parTitulaire: SyntheseRevenus["parTitulaire"] = {
    personne1: vide(), personne2: vide(), foyer: vide(),
  };
  const foyer = vide();
  let netRecurrent = 0;
  let netLocatif = 0;
  let brutLocatif = 0;
  for (const detail of details) {
    const categorie = detail.ligne.categorie || "autre";
    const titulaire = titulaireDuRevenu(detail.ligne.titulaire);
    parCategorie[categorie] ??= vide();
    parTitulaire[titulaire] ??= vide();
    for (const cible of [parCategorie[categorie], parTitulaire[titulaire], foyer]) {
      cible.brut += detail.brut;
      cible.net += detail.net;
      cible.imposable += detail.imposable;
    }
    if (detail.recurrent) {
      netRecurrent += detail.net;
      /* Une ligne sans net saisi ne compte
         nulle part, ses loyers bruts non plus (un loyer remonté d'un bien
         n'est jamais estimé). */
      if (detail.locative && !detail.netEstime) {
        netLocatif += detail.net;
        brutLocatif += detail.brut > 0 ? detail.brut : detail.net;
      }
    }
  }
  return { details, parCategorie, parTitulaire, foyer, netRecurrent, netLocatif, brutLocatif };
}

/* --- Ce que le bilan sait DÉJÀ ailleurs ---------------------------------
 *
 * Ces lignes ne sont JAMAIS stockées dans `revenus` : elles se recalculent
 * depuis leur source à chaque affichage. Les stocker donnerait deux vérités
 * qui divergent à la première correction : exactement la double saisie à
 * éviter.
 *
 * Seuls les revenus du PATRIMOINE remontent des
 * actifs (les loyers des biens). Jamais les revenus professionnels : la
 * rémunération et les dividendes saisis au bilan société ne remontent pas, le
 * CGP les saisit ici. L'étiquette s'ouvre vierge, le `revenuAnnuel` des
 * fiches anciennes ne se projette pas en ligne « Revenu annuel déclaré ».
 * Jumelle de `bilan_revenus.lignes_du_bilan`. */

interface SourceBien {
  type?: string;
  description?: string;
  loyerMensuel?: string;
  loyerAnnuel?: string;
  regimeLocatif?: string;
  /** Micro ou réel, choisi sur le bien. */
  regimeFiscalLoyers?: "" | "micro" | "reel";
  chargesDeductibles?: string;
  attribution?: string;
  /** La détention du bien, déjà ramenée aux positions du
   *  foyer (`personne1` / `personne2`) par l'écran. Quand elle est exploitable, le loyer
   *  se répartit ENTRE LES DÉTENTEURS selon leur quote-part (70 / 30). */
  repartition?: { titulaire: string; part: number }[];
}

/** La répartition d'un bien, ou `null` quand elle n'est pas exploitable : moins de deux
 *  personnes du foyer, une part absente, une somme qui n'est pas 100 %. Jumelle de
 *  `bilan_revenus.repartition_des_detenteurs`. */
function repartitionExploitable(
  repartition: SourceBien["repartition"],
): { titulaire: TitulaireRevenu; part: number }[] | null {
  if (!repartition || repartition.length < 2) return null;
  if (repartition.some((d) => !(d.part > 0) || (d.titulaire !== "personne1" && d.titulaire !== "personne2"))) return null;
  const somme = repartition.reduce((s, d) => s + d.part, 0);
  if (Math.abs(somme - 100) > 0.5) return null;
  const cumul = new Map<TitulaireRevenu, number>();
  for (const d of repartition) cumul.set(d.titulaire as TitulaireRevenu, (cumul.get(d.titulaire as TitulaireRevenu) ?? 0) + d.part);
  if (cumul.size < 2) return null;
  return [...cumul].map(([titulaire, part]) => ({ titulaire, part }));
}

function titulaireDe(attribution: string | undefined): TitulaireRevenu {
  return attribution === "personne1" || attribution === "personne2" ? attribution : "foyer";
}

/** Le régime CHOISI sur le bien prime ; sans choix, le régime de droit : le
 *  micro-foncier jusqu'à 15 000 € de loyers fonciers bruts du FOYER (CGI art.
 *  32), le micro-BIC (50 %) jusqu'à 77 700 € de loyers meublés du foyer (CGI
 *  art. 50-0), le réel au-dessus (un meublé sans choix n'est pas au réel
 *  sans charge, imposé à 100 %). Jumelle de `bilan_revenus._regime_du_bien`. */
function regimeDuBien(bien: SourceBien, fonciersDuFoyer: number, meublesDuFoyer: number): string {
  const meuble = bien.regimeLocatif === "bic";
  if (bien.regimeFiscalLoyers === "micro") return meuble ? "micro_bic" : "micro_foncier";
  if (bien.regimeFiscalLoyers === "reel") return "reel";
  if (meuble) return meublesDuFoyer > SEUIL_MICRO_BIC_SERVICES ? "reel" : "micro_bic";
  return fonciersDuFoyer > SEUIL_MICRO_FONCIER ? "reel" : "micro_foncier";
}

/** Le régime qui s'applique à chaque bien (choisi, sinon de droit), dans
 *  l'ordre des biens : celui que suit son revenu (`lignesDerivees`). Le
 *  déficit foncier proposé le lit (`lignesProposeesDesBiens`). */
export function regimesDesBiens(biens: SourceBien[] | undefined, saisies: LigneRevenu[] = []): string[] {
  const fonciersDuFoyer = fonciersBrutsDuFoyer(biens, saisies);
  const meublesDuFoyer = meublesBrutsDuFoyer(biens);
  return (biens ?? []).map((bien) => regimeDuBien(bien, fonciersDuFoyer, meublesDuFoyer));
}

/** Les loyers meublés bruts du foyer, pour le seuil du micro-BIC. Jumelle de
 *  `bilan_revenus._meubles_du_foyer`. */
function meublesBrutsDuFoyer(biens: SourceBien[] | undefined): number {
  return (biens ?? [])
    .filter((b) => b.regimeLocatif === "bic")
    .reduce((t, b) => t + Math.max(loyerAnnuelDuBien(b, montantEnNombre), 0), 0);
}

/** Le régime d'une ligne de revenus fonciers SAISIE
 *  (parts de SCPI, fiche d'avant), revu sur le foyer : au-dessus de 15 000 € de
 *  loyers fonciers bruts du foyer, le réel ; en dessous, le micro-foncier, sauf
 *  un réel déjà porté par la ligne (une option). Le régime se posait ligne à
 *  ligne (`regimeParDefaut`), ou pas du tout sur une fiche d'avant : une SCPI de
 *  5 000 € restait au micro à côté d'un bien de 12 000 € au réel, ou sans
 *  abattement. Jumelle de `bilan_revenus._regime_foncier_du_foyer`. */
function regimeFoncierDuFoyer(regime: string | null | undefined, fonciersDuFoyer: number): string {
  if (fonciersDuFoyer > SEUIL_MICRO_FONCIER) return "reel";
  return regime === "reel" ? "reel" : "micro_foncier";
}

/** Les revenus fonciers bruts du foyer : les biens loués nus, et les lignes
 *  saisies en revenus fonciers (parts de SCPI). Une ligne qui `remplace` le
 *  loyer d'un bien en est la
 *  copie détachée : le bien compte déjà. Jumelle de
 *  `bilan_revenus._fonciers_du_foyer`. */
function fonciersBrutsDuFoyer(biens: SourceBien[] | undefined, saisies: LigneRevenu[]): number {
  const loyers = (biens ?? [])
    .filter((b) => b.regimeLocatif !== "bic")
    .reduce((t, b) => t + Math.max(loyerAnnuelDuBien(b, montantEnNombre), 0), 0);
  return saisies
    .filter((l) => l.categorie === FONCIERS && !l.remplace && (!l.origine || l.origine === "saisie"))
    .reduce((t, l) => t + Math.max(montantEnNombre(l.montant_brut) || montantEnNombre(l.montant_net), 0), loyers);
}

/** Un montant réparti selon des parts (en %), au centime,
 *  au plus fort reste : les parts somment le montant (1 000,25 € en 50 / 50 :
 *  500,13 + 500,12), et l'imprimé donne les mêmes. Égalité de reste : la
 *  première part. Jumelle de `bilan_revenus._repartir_au_centime`. */
function repartirAuCentime(montant: number, parts: number[]): number[] {
  const bruts = parts.map((part) => (Math.round(montant * 100) * part) / 100);
  const bas = bruts.map((b) => Math.floor(b));
  let reste = Math.round(bruts.reduce((t, b) => t + b, 0)) - bas.reduce((t, b) => t + b, 0);
  const ordre = bruts.map((b, i) => ({ i, f: b - bas[i] })).sort((a, b) => b.f - a.f || a.i - b.i);
  for (const { i } of ordre) {
    if (reste <= 0) break;
    bas[i] += 1;
    reste -= 1;
  }
  return bas.map((c) => c / 100);
}

export function lignesDerivees(biens: SourceBien[] | undefined, saisies: LigneRevenu[] = []): LigneRevenu[] {
  const lignes: LigneRevenu[] = [];
  const fonciersDuFoyer = fonciersBrutsDuFoyer(biens, saisies);
  const meublesDuFoyer = meublesBrutsDuFoyer(biens);
  (biens ?? []).forEach((bien, rang) => {
    /* LES LOYERS SE SAISISSENT À L'ACTIF, à l'année, et remontent dans la bonne
       catégorie. Jumelle de `bilan_revenus`. */
    const annuel = loyerAnnuelDuBien(bien, montantEnNombre);
    if (annuel <= 0) return;
    const description = (bien.description || bien.type || "Bien locatif").trim();
    const meuble = bien.regimeLocatif === "bic";
    const regime = regimeDuBien(bien, fonciersDuFoyer, meublesDuFoyer);
    /* Au réel, les charges déductibles, reprise du détail d'avant
       comprise ; au réel de droit aussi (régime non choisi, foyer au-dessus
       du seuil), les charges saisies se déduisent. */
    const charges = regime === "reel" ? chargesSaisiesDuBien(bien, montantEnNombre) : 0;
    const base = {
      origine: "bien_locatif" as const, categorie: meuble ? BIC : FONCIERS, regime,
      libelle: `Loyers - ${description}`, periodicite: "annuelle", recurrent: true,
    };
    const parts = repartitionExploitable(bien.repartition);
    if (parts === null) {
      lignes.push({
        ...base, id: `bien:${rang}:loyer`, source: `bien:${rang}:loyer`,
        titulaire: titulaireDe(bien.attribution), montant_brut: String(annuel),
        ...(charges > 0 ? { abattement: "frais_reels", frais_reels: String(charges) } : { abattement: "auto" }),
      });
      return;
    }
    // Un loyer, une ligne par détenteur : sa part des loyers, et sa part des charges au réel.
    const loyers = repartirAuCentime(annuel, parts.map((p) => p.part));
    const frais = repartirAuCentime(charges, parts.map((p) => p.part));
    parts.forEach(({ titulaire }, i) => {
      lignes.push({
        ...base, id: `bien:${rang}:loyer:${titulaire}`, source: `bien:${rang}:loyer:${titulaire}`, titulaire,
        montant_brut: String(loyers[i]),
        ...(charges > 0 ? { abattement: "frais_reels", frais_reels: String(frais[i]) } : { abattement: "auto" }),
      });
    });
  });
  return lignes;
}

/** Toutes les lignes du foyer : saisies, et loyers remontés des biens non
 *  détachés (une ligne d'avant qui porte `remplace` éteint sa source). */
export function lignesDuBilan(
  saisies: LigneRevenu[],
  biens: SourceBien[] | undefined,
): LigneRevenu[] {
  const remplacees = new Set(saisies.map((l) => l.remplace).filter(Boolean) as string[]);
  const toutes = lignesDerivees(biens, saisies);
  const derivees = toutes.filter((l) => !remplacees.has(l.source!));
  /* Une ligne d'avant qui remplace le loyer
     d'un bien suit le régime de ce bien ; au réel, son net (déjà net de charges)
     ne reprend pas l'abattement de 30 % du micro. Bien disparu : la règle du
     foyer. Jumelle de `bilan_revenus.lignes_du_bilan`. */
  const regimeRemplace = new Map(toutes.filter((l) => l.categorie === FONCIERS).map((l) => [l.source!, l.regime]));
  const fonciersDuFoyer = fonciersBrutsDuFoyer(biens, saisies);
  const revues = saisies.map((l) => (
    l.categorie === FONCIERS && (!l.origine || l.origine === "saisie")
      ? {
        ...l,
        regime: (l.remplace && regimeRemplace.get(l.remplace)) || regimeFoncierDuFoyer(l.regime, fonciersDuFoyer),
      } : l
  ));
  return [...revues, ...derivees];
}

/** Les lignes saisies qui font double emploi avec une dérivée. SIGNALÉES,
 *  jamais supprimées : deux revenus réels du même ordre existent, et
 *  personne d'autre que le conseiller ne peut trancher. */
export function doublons(lignes: LigneRevenu[]): { ligneId: string; libelle: string }[] {
  const derivees = lignes.filter(
    (l) => l.origine === "patrimoine_pro" || l.origine === "bien_locatif",
  );
  const signales: { ligneId: string; libelle: string }[] = [];
  for (const ligne of lignes) {
    if (ligne.origine && ligne.origine !== "saisie") continue;
    // Le net saisi remplace le brut ; la détection lit l'un ou l'autre.
    const montant = montantEnNombre(ligne.montant_brut) || montantEnNombre(ligne.montant_net);
    if (montant <= 0) continue;
    const jumelle = derivees.find((d) => {
      const reference = montantEnNombre(d.montant_brut);
      return (
        reference > 0
        && d.titulaire === ligne.titulaire
        && d.categorie === ligne.categorie
        && Math.abs(montant - reference) <= reference * 0.01
      );
    });
    if (jumelle) signales.push({ ligneId: ligne.id, libelle: jumelle.libelle ?? "" });
  }
  return signales;
}
