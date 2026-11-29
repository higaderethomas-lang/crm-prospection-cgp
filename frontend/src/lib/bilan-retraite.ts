/**
 * La retraite du foyer, côté écran.
 *
 * Un gros sujet : le plus vendeur pour un CGP, et le plus
 * absent des outils concurrents en saisie structurée.
 *
 * CE MODULE NE RECALCULE PAS LES DROITS : l'âge du taux plein, les
 * trimestres requis et la valeur du point dépendent de la loi, de la caisse
 * et de l'année de naissance. Ils se SAISISSENT depuis le relevé de
 * carrière, qui fait foi. Ce qui se calcule ici est l'arithmétique de
 * projection, celle qui ne dépend d'aucune loi.
 *
 * Mêmes formules qu'au serveur (`services/bilan_retraite.py`), verrouillées
 * par le même corpus `tools/cas_reference_bilan.json`.
 */
import { montantEnNombre } from "@/lib/formats";
import { estRenseigne, type ParametresBilan } from "@/lib/bilan-revenus";
import { ageDepuis } from "@/lib/age";
import { blocDuPlacement, type BlocPlacement } from "@/lib/bilan-patrimoine";
import { PREFIXE_ENFANT } from "@/lib/detenteur";

export type TitulaireRetraite = "personne1" | "personne2";
const TITULAIRES: TitulaireRetraite[] = ["personne1", "personne2"];

export interface DroitsRetraite {
  titulaire: TitulaireRetraite;
  age_actuel?: string;
  age_depart_souhaite?: string;
  trimestres_acquis?: string;
  trimestres_requis?: string;
  age_taux_plein?: string;
  date_taux_plein?: string;
  regimes?: string[];
  points_agirc_arrco?: string;
  valeur_point?: string;
}

export interface PensionRetraite {
  id: string;
  titulaire: TitulaireRetraite;
  regime: string;
  montant_brut_annuel?: string;
  montant_net_annuel?: string;
  decote_surcote_pct?: string;
  /** D'où vient l'estimation : ce champ conditionne le niveau de prudence
   *  du discours du conseiller. */
  source?: string;
}

export interface ProduitRetraite {
  id: string;
  titulaire: TitulaireRetraite | "foyer";
  type: string;
  assureur?: string;
  reference?: string;
  date_ouverture?: string;
  encours?: string;
  versement_mensuel?: string;
  versements_programmes?: boolean;
  /** Les compartiments d'un PER décident de la fiscalité à la SORTIE :
   *  indispensables, pas décoratifs. */
  compartiments?: Record<string, string>;
  plafond_disponible?: string;
  reports_anterieurs?: string;
  deductibilite_utilisee?: string;
  mode_gestion?: string;
  sortie?: string;
  disponibilite?: string;
}

/** C = R x (1 - (1+r)^-n) / r. Rendement nul : simple multiplication. */
export function capitalPourUneRente(
  renteAnnuelle: number, annees: number, rendementPct: number,
): number {
  if (renteAnnuelle <= 0 || annees <= 0) return 0;
  const taux = rendementPct / 100;
  if (taux === 0) return renteAnnuelle * annees;
  return (renteAnnuelle * (1 - (1 + taux) ** -annees)) / taux;
}

/** V = C x i / ((1+i)^m - 1). */
export function effortMensuelPourUnCapital(
  capital: number, annees: number, rendementPct: number,
): number {
  if (capital <= 0 || annees <= 0) return 0;
  const mois = annees * 12;
  const i = rendementPct / 100 / 12;
  if (i === 0) return capital / mois;
  return (capital * i) / ((1 + i) ** mois - 1);
}

/** Ce que l'épargne déjà là et les versements en cours vaudront au départ.
 *  Sans lui, l'effort serait surestimé de tout ce qui est acquis. */
export function capitalFutur(
  present: number, versementMensuel: number, annees: number, rendementPct: number,
): number {
  if (annees <= 0) return present;
  const mois = annees * 12;
  const i = rendementPct / 100 / 12;
  if (i === 0) return present + versementMensuel * mois;
  return present * (1 + i) ** mois + (versementMensuel * ((1 + i) ** mois - 1)) / i;
}

export interface SyntheseRetraite {
  parTitulaire: Record<string, {
    droits: DroitsRetraite;
    pensionsNettes: number;
    source: string | null;
    encours: number;
    versementMensuel: number;
    anneesAvantDepart: number | null;
  }>;
  revenuActuel: number;
  revenuCible: number;
  pensionsEstimees: number;
  revenusComplementaires: number;
  ressourcesRetraite: number;
  tauxRemplacementPct: number | null;
  ecartAnnuel: number;
  anneesAvantDepart: number | null;
  capitalNecessaire: number;
  capitalDejaConstitue: number;
  capitalAConstituer: number;
  effortEpargneMensuel: number | null;
}

/** Ce que l'état civil d'une personne apporte au calcul retraite. */
export interface EtatCivilRetraite {
  dateNaissance?: string;
  ageDepartRetraite?: string;
}

/**
 * Les droits retraite complétés par l'état civil : l'âge de départ envisagé
 * sert à l'approche retraite et au PER.
 * La section retraite, plus précise, prime : l'état civil ne comble que ce
 * qu'elle laisse vide. Même règle qu'au serveur
 * (`services/bilan_retraite._droits_avec_etat_civil`). Sans date de naissance
 * lisible, l'âge actuel reste inconnu : rien n'est inventé.
 */
function droitsAvecEtatCivil(
  droits: DroitsRetraite, personne: EtatCivilRetraite | undefined, aujourdhui: Date,
): DroitsRetraite {
  const complets = { ...droits };
  if (!estRenseigne(complets.age_depart_souhaite) && estRenseigne(personne?.ageDepartRetraite)) {
    complets.age_depart_souhaite = String(personne?.ageDepartRetraite);
  }
  if (!estRenseigne(complets.age_actuel)) {
    const age = ageDepuis(personne?.dateNaissance, aujourdhui);
    if (age !== null) complets.age_actuel = String(age);
  }
  return complets;
}

function anneesAvantDepart(
  droits: DroitsRetraite | undefined, parametres: ParametresBilan,
): number | null {
  const age = montantEnNombre(droits?.age_actuel);
  if (age <= 0) return null;
  const depart = montantEnNombre(droits?.age_depart_souhaite)
    || parametres.retraite.age_depart_par_defaut;
  return Math.max(Math.trunc(depart - age), 0);
}

/** Une ligne du Patrimoine personnel, ce que la retraite en lit. */
export type PlacementRetraite = {
  bloc?: BlocPlacement; type?: string; encours?: string; versementMensuel?: string; attribution?: string;
};

/** L'ÉPARGNE RETRAITE DE L'ÉCRAN,
 *  les lignes du bloc « Épargne retraite » du Patrimoine personnel
 *  (`blocDuPlacement`), chacune rendue à son titulaire et à ses versements
 *  programmés (€/mois). `retraiteProduits`, l'ancienne liste
 *  qu'aucun écran ne montre plus, n'y entre plus ; le PER d'un enfant
 *  (`enfant:<id>`) non plus. `titulaireDe` résout une attribution :
 *  par défaut les seules positions `personne1` / `personne2`, tout le reste au
 *  foyer ; un appelant qui lit des `personne:<id>` passe le sien, construit sur
 *  les membres du foyer (le serveur, lui, les résout :
 *  `bilan_revenus.titulaire_depuis_attribution`). Aucun écran n'affiche
 *  aujourd'hui cette synthèse : l'épargne retraite se lit dans le Patrimoine
 *  (`BlocPlacements`) et ses versements dans Objectifs (`versementsProgrammes`).
 *  Jumelle de `bilan_retraite.epargne_retraite`. */
function epargneRetraite(
  placements: readonly PlacementRetraite[],
  titulaireDe: (attribution: string | undefined) => TitulaireRetraite | "foyer" = (attribution) => (
    attribution === "personne1" || attribution === "personne2" ? attribution : "foyer"
  ),
): { titulaire: TitulaireRetraite | "foyer"; encours: number; versementMensuel: number }[] {
  return placements
    .filter((p) => blocDuPlacement(p) === "retraite" && !(p.attribution ?? "").startsWith(PREFIXE_ENFANT))
    .map((p) => ({
      titulaire: titulaireDe(p.attribution),
      encours: montantEnNombre(p.encours ?? ""),
      versementMensuel: montantEnNombre(p.versementMensuel ?? ""),
    }));
}

export function syntheseRetraite(
  fiche: {
    retraiteDroits?: DroitsRetraite[];
    retraitePensions?: PensionRetraite[];
    placementsFinanciers?: PlacementRetraite[];
    retraiteCibleMode?: string;
    retraiteCibleMontant?: string;
    retraiteCibleTauxPct?: string;
    retraiteRevenusComplementaires?: string;
    personne1?: EtatCivilRetraite;
    personne2?: EtatCivilRetraite;
  },
  parametres: ParametresBilan,
  revenuActuel: number,
  aujourdhui = new Date(),
  titulaireDe?: (attribution: string | undefined) => TitulaireRetraite | "foyer",
): SyntheseRetraite {
  const h = parametres.retraite;
  const parTitulaire: SyntheseRetraite["parTitulaire"] = {};
  let pensions = 0;
  /* Chaque support compte UNE fois au foyer, même commun. */
  const epargne = epargneRetraite(fiche.placementsFinanciers ?? [], titulaireDe);
  const encoursTotal = epargne.reduce((s, p) => s + p.encours, 0);
  const versementsTotal = epargne.reduce((s, p) => s + p.versementMensuel, 0);

  for (const titulaire of TITULAIRES) {
    const droits = droitsAvecEtatCivil(
      (fiche.retraiteDroits ?? []).find((d) => d.titulaire === titulaire) ?? { titulaire },
      fiche[titulaire], aujourdhui,
    );
    const lignes = (fiche.retraitePensions ?? []).filter((p) => p.titulaire === titulaire);
    const nettes = lignes.reduce((s, p) => s + (estRenseigne(p.montant_net_annuel)
      ? montantEnNombre(p.montant_net_annuel)
      // Rendre zéro ferait disparaître une pension du bilan.
      : montantEnNombre(p.montant_brut_annuel)), 0);
    const produits = epargne.filter((p) => p.titulaire === titulaire || p.titulaire === "foyer");
    const encours = produits.reduce((s, p) => s + p.encours, 0);
    const versements = produits.reduce((s, p) => s + p.versementMensuel, 0);
    const sources = new Set(lignes.map((p) => p.source).filter(Boolean));
    parTitulaire[titulaire] = {
      droits,
      pensionsNettes: nettes,
      /* La source la MOINS sûre commande le discours. */
      source: sources.has("saisie_cgp") ? "saisie_cgp"
        : sources.has("estimation_outil") ? "estimation_outil"
        : sources.has("releve_officiel") ? "releve_officiel" : null,
      encours,
      versementMensuel: versements,
      anneesAvantDepart: anneesAvantDepart(droits, parametres),
    };
    pensions += nettes;
  }

  const revenuCible = fiche.retraiteCibleMode === "montant"
    && estRenseigne(fiche.retraiteCibleMontant)
    ? montantEnNombre(fiche.retraiteCibleMontant)
    : (revenuActuel * (montantEnNombre(fiche.retraiteCibleTauxPct)
      || h.taux_remplacement_cible_pct)) / 100;

  const complementaires = montantEnNombre(fiche.retraiteRevenusComplementaires);
  const ressources = pensions + complementaires;
  const ecart = Math.max(revenuCible - ressources, 0);

  const annees = TITULAIRES
    .map((t) => parTitulaire[t].anneesAvantDepart)
    .filter((a): a is number => a !== null)
    .sort((a, b) => a - b)[0] ?? null;

  const capitalNecessaire = capitalPourUneRente(
    ecart, h.duree_restitution_annees, h.rendement_restitution_pct,
  );
  const dejaConstitue = annees !== null
    ? capitalFutur(encoursTotal, versementsTotal, annees, h.rendement_annuel_pct)
    : encoursTotal;
  const aConstituer = Math.max(capitalNecessaire - dejaConstitue, 0);

  return {
    parTitulaire, revenuActuel, revenuCible,
    pensionsEstimees: pensions, revenusComplementaires: complementaires,
    ressourcesRetraite: ressources,
    tauxRemplacementPct: revenuActuel > 0 ? (ressources / revenuActuel) * 100 : null,
    ecartAnnuel: ecart, anneesAvantDepart: annees,
    capitalNecessaire, capitalDejaConstitue: dejaConstitue, capitalAConstituer: aConstituer,
    effortEpargneMensuel: annees
      ? effortMensuelPourUnCapital(aConstituer, annees, h.rendement_annuel_pct)
      : null,
  };
}
