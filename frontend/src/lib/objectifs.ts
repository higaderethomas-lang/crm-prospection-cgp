/**
 * UN OBJECTIF, ET CE QU'IL FAUT POUR LE SERVIR : un libellé, un horizon, un
 * montant.
 *
 * Tous les objectifs en colonne, chacun avec son horizon : il faut pouvoir
 * identifier, objectif par objectif, quel est l'horizon.
 *
 * POURQUOI C'EST STRUCTURANT. Un même client vise cinq ans sur un projet et
 * dix sur un autre : deux contrats de capitalisation, l'un en distribution,
 * l'autre en capitalisation. Un horizon unique pour toute la fiche - le
 * `horizonPlacement` d'avant - ne pouvait pas le dire, et le conseiller
 * n'avait nulle part où l'écrire.
 *
 * DEUX FORMES COEXISTENT DANS LE JSONB, et coexisteront : la liste de
 * libellés des fiches d'avant, et la liste de lignes que l'écran écrit
 * depuis. Aucune reprise de données : `reprendreObjectifs` lit les deux, le
 * serveur aussi (`services/bilan_foyer.objectifs_detailles`), et une fiche
 * ancienne se réécrit complète à la première correction.
 *
 * Le montant reste une CHAÎNE, comme tout montant du bilan : c'est ce
 * que produit la case de saisie, et la conversion se fait à la lecture.
 */

export type LigneObjectif = {
  /** Identifiant stable : ce qu'une ligne de
   *  business potentiel référence pour dire « cette enveloppe sert CET
   *  objectif », plutôt que de recopier son libellé (qui peut changer).
   *  Réel depuis cette date ; les objectifs plus anciens reçoivent un
   *  repli fondé sur leur RANG dans le tableau brut (`legacy:{rang}`),
   *  jamais écrit tant que la ligne n'est pas autrement resauvegardée -
   *  même précédent que les crédits historiques. */
  id: string;
  libelle: string;
  horizon: string;
  montant: string;
  /** Une ligne libre, facultative, sous
   *  « Financer un projet » et « Acquérir sa résidence » (« Études des
   *  enfants », « Achat RP à Tours »). Absente tant que rien n'est saisi : les
   *  lignes d'avant ne changent pas. Jumelle : `bilan_foyer.LigneObjectif`. */
  precision?: string;
};

/** Les horizons proposés : ceux de l'ancien Select unique, qui
 *  descend d'un cran, de la fiche à la ligne. */
export const HORIZONS_OBJECTIF = [
  "Court terme (< 3 ans)",
  "Moyen terme (3-8 ans)",
  "Long terme (> 8 ans)",
] as const;

/** Les objectifs proposés à une
 *  PERSONNE PHYSIQUE. « Autre » (champ libre) est offert en dernier par le
 *  tableau lui-même. */
export const OBJECTIFS_PERSONNE_PHYSIQUE = [
  "Préparer sa retraite",
  "Réduire sa fiscalité",
  "Faire fructifier un capital",
  "Percevoir des revenus complémentaires",
  "Acquérir sa résidence principale ou secondaire",
  "Investir dans l'immobilier locatif",
  "Protéger sa famille",
  "Préparer la transmission de son patrimoine",
  "Financer un projet",
  "Diversifier son patrimoine",
] as const;

/** Le « Montant envisagé » ne s'affiche que pour
 *  les objectifs où un chiffre sert l'allocation et les projections. Ceux-ci n'en
 *  ont pas. « Percevoir des revenus complémentaires » garde le sien (un revenu
 *  visé, en €/mois). Facultatif partout, jamais compté dans la complétude. */
const OBJECTIFS_SANS_MONTANT: ReadonlySet<string> = new Set<string>([
  "Réduire sa fiscalité",
  "Protéger sa famille",
  "Préparer la transmission de son patrimoine",
  "Diversifier son patrimoine",
]);

/** Les objectifs dont le montant est un revenu complémentaire, en €/mois. */
export const OBJECTIFS_MONTANT_MENSUEL: ReadonlySet<string> = new Set<string>([
  "Préparer sa retraite",
  "Percevoir des revenus complémentaires",
]);

/** Le champ du montant s'affiche-t-il ? Un montant déjà saisi sur un objectif
 *  « sans montant » reste affiché, donc corrigeable : il est stocké et imprimé. */
export function montantEnvisageAffiche(ligne: Pick<LigneObjectif, "libelle" | "montant">): boolean {
  return !OBJECTIFS_SANS_MONTANT.has(ligne.libelle) || ligne.montant.trim() !== "";
}

/** Les objectifs proposés à une PERSONNE MORALE (fiche société).
 *  « Placement de trésorerie » en tête, le premier sujet business sur les
 *  sociétés ; il
 *  remplace « Placer la trésorerie disponible », repris à la lecture
 *  (`LIBELLES_REPRIS`). */
export const OBJECTIFS_PERSONNE_MORALE = [
  "Placement de trésorerie",
  "Optimiser la fiscalité de la société",
  "Optimiser la rémunération du dirigeant",
  "Protéger l'entreprise",
  "Investir dans l'immobilier professionnel",
  "Structurer le patrimoine professionnel",
  "Préparer la cession ou la transmission de l'entreprise",
  "Réinvestir le produit d'une cession",
] as const;

/** Les objectifs qui ouvrent le champ « Précision ». */
export const OBJECTIFS_AVEC_PRECISION: ReadonlySet<string> = new Set<string>([
  "Financer un projet",
  "Acquérir sa résidence principale ou secondaire",
]);

/** Ce que le menu propose EN DERNIER pour sortir de la liste (« une ligne
 *  Autre avec libellé libre, en fin de liste »). Choisi, il ouvre une case libre VIERGE, où le conseiller
 *  écrit l'objectif du client ; le mot « Autre » n'est plus posé. */
export const OBJECTIF_AUTRE = "Autre";




function nouvelIdentifiant(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `obj-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

export function objectifVierge(): LigneObjectif {
  return { id: nouvelIdentifiant(), libelle: "", horizon: "", montant: "" };
}

/** Les clés d'une ligne. Une entrée qui en porte au moins une EST une ligne,
 *  fût-elle vide : c'est ce que le bouton « + » vient de poser. */
const CLES_LIGNE = ["libelle", "horizon", "montant", "precision"];

/** Les libellés renommés, lus sous leur nom d'aujourd'hui : sans quoi la ligne
 *  s'afficherait en saisie libre (hors liste). Réécrits à la première
 *  correction, comme le reste de la forme d'avant. Jumelle de
 *  `bilan_foyer.LIBELLES_OBJECTIF_REPRIS`, pour les documents. */
const LIBELLES_REPRIS: Record<string, string> = {
  "Placer la trésorerie disponible": "Placement de trésorerie",
};

const libelleRepris = (libelle: string) => LIBELLES_REPRIS[libelle] ?? libelle;

/** Une entrée du JSONB en ligne, quelle que soit sa forme. Rend `null` pour
 *  ce qu'un écran ne saurait pas montrer : les autres types, et une chaîne
 *  blanche.
 *
 *  UNE LIGNE VIDE N'EST PAS DU BRUIT, c'est une ligne qu'on vient d'ajouter
 *  et qu'on n'a pas encore remplie (défaut déjà rencontré : l'atelier du
 *  bilan reconvertissait à chaque rendu, la ligne neuve était
 *  filtrée avant d'être affichée, et le bouton « Ajouter un objectif » ne
 *  faisait rien). Elle est gardée ici et ÉPURÉE À L'ÉCRITURE par le serveur
 *  (`bilan_foyer.epurer_objectifs_vides`), comme les supports et les dettes
 *  de la fiche société. Ce qui ne s'imprime pas, ce sont les lignes sans
 *  LIBELLÉ : les documents les sautent (`objectifs_detailles`). */
function ligneDe(valeur: unknown, rang: number): LigneObjectif | null {
  if (typeof valeur === "string") {
    const libelle = libelleRepris(valeur.trim());
    return libelle ? { id: `legacy:${rang}`, libelle, horizon: "", montant: "" } : null;
  }
  if (valeur && typeof valeur === "object") {
    const brut = valeur as Record<string, unknown>;
    if (!CLES_LIGNE.some((cle) => cle in brut)) return null;
    const precision = typeof brut.precision === "string" ? brut.precision : "";
    return {
      id: typeof brut.id === "string" && brut.id ? brut.id : `legacy:${rang}`,
      libelle: libelleRepris(String(brut.libelle ?? "").trim()),
      horizon: String(brut.horizon ?? ""),
      montant: String(brut.montant ?? ""),
      ...(precision ? { precision } : {}),
    };
  }
  return null;
}

/** Ce que le serveur détient, rendu prêt à l'écran. Même rôle que
 *  `reprendreDonnees` pour la fiche société : l'écran ne manipule qu'UNE
 *  forme, celle d'aujourd'hui. */
export function reprendreObjectifs(valeur: unknown): LigneObjectif[] {
  if (!Array.isArray(valeur)) return [];
  return valeur
    .map((brut, rang) => ligneDe(brut, rang))
    .filter((ligne): ligne is LigneObjectif => ligne !== null);
}


/** L'ordre des lignes EST l'ordre de priorité.
 *  Déplace la ligne `de` à la place `vers` (par la poignée seulement). */
export function deplacerObjectif(lignes: LigneObjectif[], de: number, vers: number): LigneObjectif[] {
  if (de === vers || de < 0 || vers < 0 || de >= lignes.length || vers >= lignes.length) return lignes;
  const suite = [...lignes];
  const [ligne] = suite.splice(de, 1);
  suite.splice(vers, 0, ligne);
  return suite;
}
