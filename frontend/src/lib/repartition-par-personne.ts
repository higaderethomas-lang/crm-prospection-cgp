/**
 * LA RÉPARTITION PAR PERSONNE EN BARRES. Règle de l'outil : camembert pour la
 * répartition par catégorie, barres pour la répartition par personne. Un calcul,
 * trois écrans : le bandeau du patrimoine net, les revenus, le patrimoine
 * financier des Objectifs. Rien ne se recalcule ici : l'appelant apporte des
 * montants déjà comptés (`contributions`), le module les cumule par détenteur,
 * les arrondit et dit le pourcentage.
 *
 * Les règles chiffrées :
 * - MONTANTS : à l'euro, par la méthode du plus fort reste, pour que les
 *   lignes affichées somment le total affiché, à l'euro près (3 x 33,33 €
 *   s'affichent 33 + 33 + 34, pas 33 + 33 + 33 sous un total de 100 €).
 * - POURCENTAGES : entiers, plus fort reste aussi ; ils somment 100 % quand le
 *   total est positif. Aucun écart d'arrondi à expliquer.
 * - TOTAL NUL OU NÉGATIF (des crédits plus gros que les biens) : un
 *   pourcentage d'un total négatif ne se lit pas ; aucun n'est donné (`null`,
 *   l'écran écrit « - »). Les montants restent, signés.
 * - DÉTENTEUR NÉGATIF (ses crédits dépassent ses biens) sous un total
 *   positif : son montant et son pourcentage sont négatifs (200 000 € et
 *   -50 000 € sur 150 000 € : 133 % et -33 %, qui somment 100 %). Sa barre
 *   part du même bord, à sa taille, dans la couleur des montants négatifs.
 * - BARRES : la longueur dit la part du montant (en valeur absolue) dans la
 *   somme des valeurs absolues. Tous positifs, c'est le pourcentage même.
 * - DÉTENTEUR À 0 € : sa ligne tombe, sauf `toujours` (les personnes d'un
 *   couple et le commun : « rien en commun » est une information).
 * - TOTAL AFFICHÉ : l'écran additionne son total par
 *   catégorie, les lignes par détenteur ; en flottants, un net de
 *   164 011,50 € vaut 164 011,49999999997 d'un côté (« 164 011 € ») et
 *   164 011,5 de l'autre (« 164 012 € »). L'appelant passe le total qu'il
 *   affiche (`totalAffiche`) : les lignes somment son arrondi. Un écart de plus
 *   d'un euro n'est pas un arrondi : il ne se répartit pas en douce, les
 *   lignes gardent leur propre somme.
 */
import { COULEUR_COMMUN, PALETTE_GRAPHES } from "@/lib/graphes";

/** Un détenteur possible, dans l'ordre d'affichage. */
export interface DetenteurRepartition {
  cle: string;
  libelle: string;
  couleur?: string;
  /** La ligne reste à 0 € (personnes d'un couple, commun). */
  toujours?: boolean;
}

interface LigneRepartition {
  cle: string;
  libelle: string;
  couleur?: string;
  /** À l'euro. */
  montant: number;
  /** Entier ; `null` quand le total n'est pas positif. */
  pourcentage: number | null;
  /** La longueur de la barre, de 0 à 100. */
  largeur: number;
  negatif: boolean;
}

export interface Repartition {
  lignes: LigneRepartition[];
  /** Le total à l'euro : la somme exacte des montants des lignes. */
  total: number;
}

/** L'arrondi à l'unité de l'affichage (`Intl`, `euros`) : la moitié s'éloigne de zéro. */
export function arrondiAffiche(valeur: number): number {
  const arrondi = Math.sign(valeur) * Math.round(Math.abs(valeur));
  return arrondi === 0 ? 0 : arrondi;
}

/** Des entiers qui somment l'arrondi de la somme (plus fort reste ; à reste
 *  égal, le premier), ou `totalAffiche` arrondi quand il n'en diffère que
 *  d'un euro au plus (E1). Marche aussi avec des valeurs négatives. */
export function arrondisQuiSomment(valeurs: readonly number[], totalAffiche?: number): number[] {
  const propre = arrondiAffiche(valeurs.reduce((somme, v) => somme + v, 0));
  const affiche = totalAffiche !== undefined && Number.isFinite(totalAffiche) ? arrondiAffiche(totalAffiche) : null;
  const cible = affiche !== null && Math.abs(affiche - propre) <= 1 ? affiche : propre;
  const bas = valeurs.map((v) => Math.floor(v + 1e-9));
  let reste = cible - bas.reduce((somme, b) => somme + b, 0);
  const parReste = valeurs
    .map((v, rang) => ({ rang, ecart: v - bas[rang] }))
    .sort((a, b) => b.ecart - a.ecart || a.rang - b.rang);
  for (let k = 0; reste > 0 && parReste.length > 0; k += 1, reste -= 1) {
    bas[parReste[k % parReste.length].rang] += 1;
  }
  /* Une cible sous la somme des parties entières (le total affiché arrondi
     vers le bas) : l'euro se retire au plus petit reste (à reste égal, le dernier). */
  for (let k = 0; reste < 0 && parReste.length > 0; k += 1, reste += 1) {
    bas[parReste[parReste.length - 1 - (k % parReste.length)].rang] -= 1;
  }
  return bas.map((b) => (b === 0 ? 0 : b));
}

/** Le libellé et la clé d'un montant qu'aucun détenteur connu ne porte. */
export const CLE_NON_ATTRIBUE = "non-attribue";

/** Les lignes d'un foyer, dans l'ordre de l'écran (le référent en
 *  tête) : les personnes, le commun, puis les enfants. Les couleurs sont
 *  celles des graphiques par personne (`dansLOrdreDesPersonnes`) : la
 *  palette au rang pour les personnes, le gris du commun (P2-28).
 *  - Couple : chaque personne et le commun restent à 0 € (« rien en commun »
 *    se lit) ; seul : la personne, le reste s'il porte un montant.
 *  - Enfants : la ligne n'existe que si un actif est au nom d'un enfant
 *    (`enfants`), même à 0 €. */
export function detenteursDuFoyer({ personnes, commun, couple, enfants }: {
  personnes: readonly { cle: string; libelle: string }[];
  commun: { cle: string; libelle: string };
  couple: boolean;
  enfants?: { cle: string; libelle: string } | null;
}): DetenteurRepartition[] {
  return [
    ...personnes.map((p, rang) => ({
      ...p, couleur: PALETTE_GRAPHES[rang % PALETTE_GRAPHES.length], toujours: couple || rang === 0,
    })),
    { ...commun, couleur: COULEUR_COMMUN, toujours: couple },
    ...(enfants ? [{ ...enfants, couleur: PALETTE_GRAPHES[3], toujours: true }] : []),
  ];
}

/**
 * La répartition des `contributions` entre les `detenteurs` (dans leur ordre).
 * Une contribution d'une clé inconnue va à « Non attribué » (dernière ligne) :
 * le total reste juste.
 */
export function repartitionParPersonne(
  detenteurs: readonly DetenteurRepartition[],
  contributions: readonly { cle: string; montant: number }[],
  libelleNonAttribue = "Non attribué",
  /** Le total que l'écran affiche au-dessus des lignes (E1). */
  totalAffiche?: number,
): Repartition {
  const connus = new Set(detenteurs.map((d) => d.cle));
  const tous: DetenteurRepartition[] = [...detenteurs];
  const cumul = new Map<string, number>();
  for (const { cle, montant } of contributions) {
    if (!Number.isFinite(montant)) continue;
    const cible = connus.has(cle) ? cle : CLE_NON_ATTRIBUE;
    if (cible === CLE_NON_ATTRIBUE && !connus.has(CLE_NON_ATTRIBUE)) {
      connus.add(CLE_NON_ATTRIBUE);
      tous.push({ cle: CLE_NON_ATTRIBUE, libelle: libelleNonAttribue, couleur: "hsl(var(--muted-foreground) / 0.5)" });
    }
    cumul.set(cible, (cumul.get(cible) ?? 0) + montant);
  }
  const arrondis = arrondisQuiSomment(tous.map((d) => cumul.get(d.cle) ?? 0), totalAffiche);
  const gardees = tous
    .map((d, rang) => ({ ...d, montant: arrondis[rang] }))
    .filter((d) => d.montant !== 0 || d.toujours);
  const total = gardees.reduce((somme, d) => somme + d.montant, 0);
  const pourcents = total > 0 ? arrondisQuiSomment(gardees.map((d) => (d.montant / total) * 100)) : null;
  const absolus = gardees.reduce((somme, d) => somme + Math.abs(d.montant), 0);
  return {
    total,
    lignes: gardees.map((d, rang) => ({
      cle: d.cle,
      libelle: d.libelle,
      couleur: d.couleur,
      montant: d.montant,
      pourcentage: pourcents ? pourcents[rang] : null,
      largeur: absolus > 0 ? (Math.abs(d.montant) / absolus) * 100 : 0,
      negatif: d.montant < 0,
    })),
  };
}

/** Une répartition par personne ne dit quelque chose qu'à partir de deux
 *  lignes, dont une au moins porte un montant (un couple sans rien de saisi
 *  n'affiche pas trois lignes à 0 €). */
export function repartitionAffichable(repartition: Repartition): boolean {
  return repartition.lignes.length >= 2 && repartition.lignes.some((ligne) => ligne.montant !== 0);
}
