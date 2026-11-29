/**
 * LA SYNTHÈSE EN TÊTE DU PATRIMOINE : la répartition par
 * classe d'actifs et la valeur nette, calculées. C'est l'appui du discours
 * (« l'épargne de précaution est surcalibrée », « l'exposition à l'immobilier
 * est trop forte ») : rien ne s'y saisit. Même enrobage que l'anneau des
 * revenus (`BlocRevenus`).
 */
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";

import { BarresParPersonne } from "@/components/crm/BarresParPersonne";
import { Card, CardContent } from "@/components/ui/card";
import { pourcentagesEntiers, type PartPatrimoine } from "@/lib/bilan-patrimoine";
import { euros, pourcentage } from "@/lib/formats";
import { repartitionAffichable, type Repartition } from "@/lib/repartition-par-personne";
import {
  PALETTE_GRAPHES, styleItemTooltip, styleLabelTooltip, styleTooltip,
} from "@/lib/graphes";

/** Une couleur fixe par classe d'actifs
 *  (jetons `--classe-*` de `index.css`, nuances de la charte), la même d'une
 *  fiche à l'autre ; la palette au rang ne sert qu'à une classe inconnue. */
const COULEURS_CLASSES: Record<string, string> = {
  immobilier: "hsl(var(--classe-immobilier))",
  comptes: "hsl(var(--classe-disponibilites))",
  investie: "hsl(var(--classe-supports))",
  retraite: "hsl(var(--classe-retraite))",
  alternatifs: "hsl(var(--classe-alternatifs))",
  societes: "hsl(var(--classe-societes))",
};
const couleurDe = (part: PartPatrimoine, rang: number) =>
  COULEURS_CLASSES[part.code] ?? PALETTE_GRAPHES[rang % PALETTE_GRAPHES.length];

export function SynthesePatrimoine({ parts: partsServies, valeurNette, passif, parDetenteur }: {
  parts: PartPatrimoine[];
  valeurNette: number;
  passif: number;
  /** Le patrimoine net par détenteur, en barres,
   *  dans la moitié droite (`lib/patrimoine-par-detenteur`). */
  parDetenteur?: Repartition;
}) {
  /* La légende se lit du plus gros au plus petit (l'immobilier en
     tête, d'ordinaire) ; l'anneau suit le même ordre. */
  const parts = [...partsServies].sort((a, b) => b.valeur - a.valeur);
  const actifs = parts.reduce((total, part) => total + part.valeur, 0);
  // La somme des parts fait 100 %, comme la légende du bilan imprimé.
  const pourcents = pourcentagesEntiers(parts.map((part) => part.valeur));
  /* Des dettes sans actif donnent une valeur nette négative, imprimée telle
     quelle au bilan : elle s'affiche aussi ici. Rien du tout : pas de 0 €
     trompeur. */
  if (actifs <= 0 && passif <= 0) return null;
  /* Sans moitié droite (personne seule, rien à répartir), la gauche garde toute la largeur. */
  const barres = parDetenteur && repartitionAffichable(parDetenteur) ? parDetenteur : null;
  const valeur = (
    <div className={`space-y-1 ${barres ? "" : "md:col-span-2 min-[1400px]:col-span-1"}`}>
      {/* « Patrimoine net », le nom de l'imprimé, plutôt que « Valeur nette du
          patrimoine ». */}
      <p className="text-sm font-medium text-muted-foreground">Patrimoine net</p>
      <p className="typo-kpi-value tabular-nums">{euros(valeurNette)}</p>
      <p className="text-xs text-muted-foreground" data-testid="actifs-et-credits">
        {/* « X € d'actifs · Y € de crédits ».
            Chaque moitié d'un seul tenant ; sur un téléphone, la ligne
            ne se coupe qu'après le point médian, qui reste en fin de ligne. */}
        <span className="whitespace-nowrap">{euros(actifs)} d'actifs{"\u00a0"}·</span> <span className="whitespace-nowrap">{euros(passif)} de crédits</span>
      </p>
    </div>
  );
  /* Sans actif, pas d'anneau vide : la valeur nette seule. */
  const anneauEtLegende = actifs > 0 && (
    <>
      <div className={`${barres ? "shrink-0" : "mx-auto"} h-40 w-40`} role="img" aria-label="Répartition du patrimoine par classe d'actifs">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              isAnimationActive={false}
              data={parts} dataKey="valeur" nameKey="nom"
              /* Une seule classe (100 %) : ni écart ni trait de séparation, un anneau plein. */
              innerRadius={48} outerRadius={76} paddingAngle={parts.length > 1 ? 2 : 0}
              stroke="hsl(var(--card))" strokeWidth={parts.length > 1 ? 2 : 0}
            >
              {parts.map((part, rang) => (
                <Cell key={part.code} fill={couleurDe(part, rang)} />
              ))}
            </Pie>
            <Tooltip
              contentStyle={styleTooltip} itemStyle={styleItemTooltip} labelStyle={styleLabelTooltip}
              formatter={(valeur: number) => euros(valeur)}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
      {/* La légende reste juste à côté de
          l'anneau, en colonnes : pastille, classe d'actifs, pourcentage,
          montant (« Immobilier 81 % 570 000 € »). La liste prend la largeur
          de son contenu : rien n'est rejeté à l'extrême droite. */}
      <ul className="grid w-fit max-w-full grid-cols-[0.5rem_minmax(0,auto)_auto_auto] items-center gap-x-3 gap-y-1.5 text-sm" data-testid="legende-patrimoine">
        {parts.map((part, rang) => (
          <li key={part.code} className="col-span-4 grid grid-cols-subgrid items-center">
            <span
              aria-hidden className="h-2 w-2 rounded-full"
              style={{ backgroundColor: couleurDe(part, rang) }}
            />
            <span className="min-w-0 truncate" title={part.nom}>{part.nom}</span>
            <span className="text-right tabular-nums text-muted-foreground">
              {pourcentage(pourcents[rang], 0)}
            </span>
            <span className="text-right tabular-nums">{euros(part.valeur)}</span>
          </li>
        ))}
      </ul>
    </>
  );
  if (!barres) {
    return (
      <Card className="marque-card">
        {/* L'anneau et sa lecture côte à côte, chiffres à droite : c'est le discours
            du rendez-vous, il se lit sans survoler le graphique. */}
        {/* La première colonne prend la largeur
            de sa ligne « X € d'actifs · Y € de crédits », qui ne se couperait
            qu'à l'étroit dans 13rem. */}
        <CardContent className="grid grid-cols-[minmax(0,1fr)] gap-6 p-6">
          <div className="grid grid-cols-[minmax(0,1fr)] items-center gap-6 md:grid-cols-[10rem_minmax(0,1fr)] min-[1400px]:grid-cols-[max-content_10rem_minmax(0,1fr)]">
            {valeur}
            {anneauEtLegende}
          </div>
        </CardContent>
      </Card>
    );
  }
  /* La moitié droite porte la répartition par détenteur, derrière un fin
     trait vertical ; la valeur nette, l'anneau et sa légende restent à
     gauche, reconnaissables.
     Une grille de gauche à paliers d'ÉCRAN, pensée pour toute la carte, ne
     tiendrait pas dans une moitié : la colonne des noms de classe tomberait
     à 0 px et les montants passeraient sous les barres. La gauche
     s'empile donc (valeur nette, puis l'anneau et sa légende côte à côte, la
     légende sous l'anneau s'ils ne tiennent pas) et le partage se décide sur la
     largeur de la CARTE (requête de conteneur), pas de l'écran : à 1 024 px
     d'écran la carte n'a que ~400 px. La gauche prend la largeur de l'anneau et
     de sa légende (`auto`), les barres le reste ; en dessous de 51rem, les
     barres passent dessous, derrière un trait horizontal. Le conteneur est un
     enveloppant sans grille (jamais `container-type` sur la grille). */
  return (
    <Card className="marque-card">
      <CardContent className="p-6">
        <div className="[container-type:inline-size]" data-testid="synthese-conteneur">
          <div
            data-testid="synthese-moities"
            className="grid grid-cols-[minmax(0,1fr)] gap-6 [@container(min-width:40rem)]:grid-cols-[minmax(0,auto)_minmax(18rem,1fr)]"
          >
            <div className="min-w-0 space-y-4" data-testid="synthese-gauche">
              {valeur}
              {anneauEtLegende && <div className="flex flex-wrap items-center gap-x-6 gap-y-3">{anneauEtLegende}</div>}
            </div>
            <div
              className="min-w-0 self-center border-t border-border/60 pt-4 [@container(min-width:40rem)]:border-l [@container(min-width:40rem)]:border-t-0 [@container(min-width:40rem)]:pl-6 [@container(min-width:40rem)]:pt-0"
              data-testid="synthese-droite"
            >
              <BarresParPersonne repartition={barres} titre="Répartition par détenteur" testId="repartition-par-detenteur" />
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
