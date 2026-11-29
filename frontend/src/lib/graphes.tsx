/**
 * L'enrobage commun des graphes Recharts : palette catégorielle, tooltip,
 * légende. Les graphes tirent tous du même endroit, cohérents avec le reste
 * de l'application et toujours aux mêmes couleurs.
 *
 * Une palette propre en HSL brut, sans jeton de charte, et une légende qui
 * écrirait le libellé DANS la couleur de la part (l'or à 11 px sur blanc ne
 * se lit pas) feraient chaque graphe à sa façon. Une couleur qui change ici
 * change partout.
 */

import { nombre } from "@/lib/formats";

/* Palette catégorielle : jetons de la charte ENTRELACÉS chaud / vert, en
   boucle au-delà.
 *
 * PAS DE DOUBLONS EXACTS : `--accent` et `--marque-gold` valent tous deux
 * `35 51% 64%` - un graphe à deux parts qui ouvrirait sur les deux rendrait
 * deux fois la même couleur, et sa légende distinguerait deux catégories que
 * l'anneau confond. Même doublon possible avec `--marque-green` et
 * `--primary`, tous deux `169 41% 15%`.
 *
 * L'ORDRE est validé au validateur dataviz (séparation daltonisme 14,9,
 * vision normale 23,4) : or, vert,
 * orange, vert profond. Deux chauds ne se touchent jamais - l'or et l'alerte
 * partagent la teinte 35 (ΔE 5,6, indiscernables côte à côte), le vert les
 * sépare. Le gris s'intercale ensuite pour la même raison, entre les deux
 * verts sombres. */
export const PALETTE_GRAPHES = [
  "hsl(var(--marque-gold))",
  "hsl(var(--marque-success))",
  "hsl(var(--marque-warning))",
  "hsl(var(--marque-green))",
  "hsl(var(--muted-foreground))",
  "hsl(var(--marque-green-light))",
];

/* La part « Commun » d'un graphique par
   personne. Au rang de la palette, elle prendrait `--marque-warning` juste après
   l'or de la première personne : deux beiges de même teinte (35), confondus
   dans l'anneau. Le gris neutre de la palette des classes d'actifs
   (`--classe-alternatifs`, 50 % en clair, 72 % en sombre) ne ressemble ni à l'or
   ni au vert des personnes, et ne passe pour aucune d'elles. */
export const COULEUR_COMMUN = "hsl(var(--classe-alternatifs))";

/* Tooltip carte à ombre douce. */
export const styleTooltip = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: 10,
  boxShadow: "var(--shadow-card-hover)",
  fontSize: 12,
};
/* Le texte du tooltip porte l'encre du texte, jamais la couleur de série
   (l'identité vient de la pastille de légende, pas du texte coloré). */
export const styleItemTooltip = { color: "hsl(var(--foreground))" };
export const styleLabelTooltip = { color: "hsl(var(--muted-foreground))", fontWeight: 500 };


/* Le repère d'un graphe en base 100, sur l'axe comme dans l'infobulle : une
   décimale, virgule française (« 116,8 »). Nommé pour être testé : écrit
   en ligne dans le JSX, rien ne garderait l'axe de repasser au « 116.8 » de
   `String(number)`. */
export const repereBase100 = (valeur: number) => nombre(valeur, 1);

/* Le repère d'un axe en pourcentage : entier sans décimale, sinon une,
   virgule française. Espace
   INSÉCABLE avant le pourcent, en échappement (le glyphe littéral est refusé
   par eslint) : avec l'espace ordinaire, Recharts couperait le repère le plus
   large, « -16 % » en 32 px pour 44 px d'axe, et poserait le « % » seul sur la
   ligne des années. Sorti du JSX pour être testé. */
export const reperePourcentage = (valeur: number) =>
  `${nombre(valeur, Number.isInteger(valeur) ? 0 : 1)}\u00a0%`;
