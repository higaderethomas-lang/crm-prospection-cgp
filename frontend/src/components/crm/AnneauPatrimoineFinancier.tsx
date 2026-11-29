/**
 * Le patrimoine financier en anneau, avec la légende compacte de la
 * synthèse du patrimoine (pastille, part, pourcentage, montant). Il montre
 * d'un coup d'oeil des liquidités surpondérées ou des actifs déjà très
 * investis. Rien ne s'y saisit.
 */
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";

import { pourcentagesEntiers, type PartPatrimoine } from "@/lib/bilan-patrimoine";
import { euros, pourcentage } from "@/lib/formats";
import { styleItemTooltip, styleLabelTooltip, styleTooltip } from "@/lib/graphes";

/** Les jetons de couleur des classes d'actifs (`index.css`), ceux de la synthèse. */
const COULEURS: Record<string, string> = {
  comptes: "hsl(var(--classe-disponibilites))",
  investie: "hsl(var(--classe-supports))",
  retraite: "hsl(var(--classe-retraite))",
  alternatifs: "hsl(var(--classe-alternatifs))",
};

export function AnneauPatrimoineFinancier({ parts, decouvert = 0 }: {
  parts: PartPatrimoine[];
  /** Un découvert déduit du total, hors de l'anneau : sa ligne en fin de légende. */
  decouvert?: number;
}) {
  // La somme des pourcentages fait 100.
  const pourcents = pourcentagesEntiers(parts.map((part) => part.valeur));
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="h-32 w-32 shrink-0" role="img" aria-label="Répartition du patrimoine financier">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              isAnimationActive={false}
              data={parts} dataKey="valeur" nameKey="nom"
              innerRadius={38} outerRadius={60} paddingAngle={parts.length > 1 ? 2 : 0}
              stroke="hsl(var(--card))" strokeWidth={parts.length > 1 ? 2 : 0}
            >
              {parts.map((part) => <Cell key={part.code} fill={COULEURS[part.code]} />)}
            </Pie>
            <Tooltip
              contentStyle={styleTooltip} itemStyle={styleItemTooltip} labelStyle={styleLabelTooltip}
              formatter={(valeur: number) => euros(valeur)}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="grid w-fit max-w-full grid-cols-[0.5rem_minmax(0,auto)_auto_auto] items-center gap-x-3 gap-y-1.5 text-sm" data-testid="legende-patrimoine-financier">
        {parts.map((part, rang) => (
          <li key={part.code} className="col-span-4 grid grid-cols-subgrid items-center">
            <span aria-hidden className="h-2 w-2 rounded-full" style={{ backgroundColor: COULEURS[part.code] }} />
            <span className="min-w-0 truncate" title={part.nom}>{part.nom}</span>
            <span className="text-right tabular-nums text-muted-foreground">{pourcentage(pourcents[rang], 0)}</span>
            <span className="text-right tabular-nums">{euros(part.valeur)}</span>
          </li>
        ))}
        {decouvert > 0 && (
          <li className="col-span-4 grid grid-cols-subgrid items-center">
            <span aria-hidden />
            <span className="min-w-0 truncate">Découvert bancaire</span>
            <span aria-hidden />
            <span className="text-right tabular-nums">{euros(-decouvert)}</span>
          </li>
        )}
      </ul>
    </div>
  );
}
