/**
 * LA RÉPARTITION PAR PERSONNE EN BARRES. Règle de l'outil : camembert pour
 * la répartition par
 * catégorie, barres pour la répartition par personne. Une ligne par
 * détenteur : nom, barre horizontale, pourcentage, montant ; les colonnes de
 * la légende des anneaux voisins (nom, %, montant), en 14 px. Le calcul vit
 * dans `lib/repartition-par-personne` ; rien ne s'y saisit.
 *
 * Elle se pose à droite d'un camembert, séparée par un fin trait vertical
 * (`CLASSE_VOLET_BARRES`) ; à l'étroit, sous lui, séparée par un trait
 * horizontal.
 */
import type { ReactNode } from "react";

import { euros, pourcentage } from "@/lib/formats";
import { PALETTE_GRAPHES } from "@/lib/graphes";
import type { Repartition } from "@/lib/repartition-par-personne";

/** Le volet de droite : le trait vertical qui le sépare du camembert. */
export const CLASSE_VOLET_BARRES =
  "min-w-0 border-t border-border/60 pt-4 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0";

const COULEUR_NEGATIF = "hsl(var(--destructive))";

export function BarresParPersonne({ repartition, titre, unite, testId = "barres-par-personne" }: {
  repartition: Repartition;
  titre: string;
  /** Écrite en petit après chaque montant (« /an ») */
  unite?: ReactNode;
  testId?: string;
}) {
  return (
    <div className="min-w-0 space-y-3" data-testid={testId}>
      <p className="text-xs font-medium text-muted-foreground">{titre}</p>
      <ul
        className="grid grid-cols-[minmax(0,auto)_minmax(3rem,1fr)_auto_auto] items-center gap-x-3 gap-y-2.5 text-sm"
        aria-label={titre}
      >
        {repartition.lignes.map((ligne, rang) => {
          const couleur = ligne.negatif ? COULEUR_NEGATIF : ligne.couleur ?? PALETTE_GRAPHES[rang % PALETTE_GRAPHES.length];
          return (
            <li key={ligne.cle} className="col-span-4 grid grid-cols-subgrid items-center" data-testid="ligne-barre">
              {/* « Non attri... » à 1 280 px : le nom passe à
                  la ligne plutôt que de se tronquer. */}
              <span className="min-w-0 break-words" title={ligne.libelle}>{ligne.libelle}</span>
              <span aria-hidden className="h-2 w-full overflow-hidden rounded-full bg-muted">
                <span
                  className="block h-full rounded-full" data-testid="barre"
                  style={{ width: `${ligne.largeur}%`, backgroundColor: couleur }}
                />
              </span>
              <span className="text-right tabular-nums text-muted-foreground">
                {ligne.pourcentage === null ? "-" : pourcentage(ligne.pourcentage, 0)}
              </span>
              <span className={`text-right tabular-nums ${ligne.negatif ? "text-[hsl(var(--marque-destructive-texte))]" : ""}`}>
                {euros(ligne.montant)}
                {unite && <span className="text-xs text-muted-foreground">{unite}</span>}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
