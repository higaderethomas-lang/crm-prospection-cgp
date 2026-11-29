/**
 * Règles d'affichage du pipe commercial, partagées par le kanban, la liste
 * Prospects et les modales d'étape. Fonctions pures, aucune dépendance React.
 */
import {
  LIBELLES_ETAPE,
  type EtapeOpportunite,
  type PotentielAgrege,
} from "@/lib/api-types";
import { montantCompact } from "@/lib/formats";
import { decouperNomAffiche, initialesConseillers, nomComplet } from "@/lib/noms";

export const libelleCourtEtape = (e: EtapeOpportunite) => LIBELLES_ETAPE[e].split(" · ")[0];

/* La prime annuelle ne compte pas : le pipe ne montre que PU/PP/PS, le
   panneau BP de la modale d'étape ne doit pas bloquer sur un montant que
   rien n'affiche. */

/** Paliers de la pastille de taille du kanban : quatre paliers sur la PU
 *  seule. */
const SEUIL_DOSSIER_TRES_GROS = 5_000_000;
const SEUIL_DOSSIER_GROS = 1_000_000;
const SEUIL_DOSSIER_MOYEN = 100_000;
export type PalierDossier = "tres_gros" | "gros" | "moyen" | "petit";

/**
 * La taille d'un dossier sur sa carte : la PU seule, sans y ajouter la PS.
 * La PP est annuelle et ne s'additionne pas ;
 * seule, elle s'affiche « /an » au petit palier. Ni PU ni PP : pas de
 * pastille.
 */
export function tailleDossier(p: PotentielAgrege): { montant: string; palier: PalierDossier } | null {
  const pu = p.montant_pu;
  if (pu > 0) {
    // Le palier se lit sur le montant AFFICHÉ, arrondi comme `montantCompact`
    // (au millier en k€, à la centaine de mille en M€) : 99 600 s'écrit
    // « 100 k€ », 4 960 000 « 5 M€ », et chacun doit en avoir la teinte.
    const affiche = pu >= 999_500 ? Math.round(pu / 100_000) * 100_000 : Math.round(pu / 1000) * 1000;
    const palier: PalierDossier = affiche >= SEUIL_DOSSIER_TRES_GROS ? "tres_gros"
      : affiche >= SEUIL_DOSSIER_GROS ? "gros"
      : affiche >= SEUIL_DOSSIER_MOYEN ? "moyen" : "petit";
    return { montant: montantCompact(pu), palier };
  }
  if (p.montant_pp_annualise > 0) {
    return { montant: `${montantCompact(p.montant_pp_annualise)}/an`, palier: "petit" };
  }
  return null;
}

/** Le repère du conseiller sur une carte du kanban : initiales, nom complet
 *  au survol, teinte propre à chacun. */
export interface RepereConseiller {
  initiales: string;
  nom: string;
  teinte: string;
}

const TEINTES_CONSEILLER = ["statut-pastille-green", "statut-pastille-amber", "statut-pastille-blue"];

/**
 * Les repères de tous les conseillers que le pipe peut montrer : le
 * référentiel de l'équipe d'abord (prénom et nom séparés, ordre stable : un
 * filtre ne change ni les initiales ni la teinte de personne), puis les
 * conseillers des cartes absents du référentiel, recoupés depuis leur nom
 * affiché. Les collisions d'initiales se tranchent sur l'ensemble.
 */
export function reperesConseillers(
  referentiel: { id: string; prenom: string | null; nom: string }[],
  cartes: { conseiller_id: string | null; conseiller_nom: string | null }[],
): Map<string, RepereConseiller> {
  const personnes = new Map<string, { id: string; prenom: string | null; nom: string | null; affiche: string }>();
  for (const c of referentiel) {
    personnes.set(c.id, { ...c, affiche: nomComplet(c.prenom, c.nom) });
  }
  for (const carte of cartes) {
    if (!carte.conseiller_id || !carte.conseiller_nom || personnes.has(carte.conseiller_id)) continue;
    const { prenom, nom } = decouperNomAffiche(carte.conseiller_nom);
    personnes.set(carte.conseiller_id, { id: carte.conseiller_id, prenom, nom, affiche: carte.conseiller_nom });
  }
  const liste = [...personnes.values()];
  const initiales = initialesConseillers(liste);
  return new Map(liste.map((p, i) => [p.id, {
    initiales: initiales.get(p.id) ?? "",
    nom: p.affiche,
    teinte: TEINTES_CONSEILLER[i % TEINTES_CONSEILLER.length],
  }]));
}

/**
 * Couleur d'une étape du pipe : une seule source pour tous les écrans qui
 * la dessinent (pastille de la liste Prospects et du kanban, funnel du
 * tableau de bord, répartition par étape d'Analytics) : des palettes locales
 * finiraient par se contredire.
 * Tokens de la palette (index.css), du plus sombre (R-1) au plus clair (R1).
 */
const TOKEN_COULEUR_ETAPE: Record<EtapeOpportunite, string> = {
  r_moins_1: "--marque-green",
  r0: "--marque-green-light",
  r1: "--marque-gold",
};

export const couleurEtape = (e: EtapeOpportunite): string =>
  `hsl(var(${TOKEN_COULEUR_ETAPE[e]}))`;
