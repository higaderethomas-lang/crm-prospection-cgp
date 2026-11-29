/** Totaux d'une colonne du kanban. */
import { montantCompact } from "@/lib/formats";
import type { PotentielAgrege } from "@/lib/api-types";

/* Totaux de l'étape, dans l'entête de colonne : ce qui compte d'un coup
   d'oeil est ce que pèse un R0 entier, pas ce que pèse une personne.
   Emplacements fixes même à zéro : l'alignement d'une colonne à l'autre est
   ce qui rend la comparaison possible, et "PS 0€" est une information. Même
   ordre que le bandeau global de l'onglet, sur toutes les colonnes. */
export function StepSummary({ totaux }: { totaux: PotentielAgrege }) {
  const lignes: [string, number][] = [
    ["PU", totaux.montant_pu],
    ["PP", totaux.montant_pp_annualise],
    ["PS", totaux.montant_ps],
  ];
  return (
    /* Filet de séparation entre l'identité de l'étape et ses montants : deux
       lectures différentes dans le même entête. */
    <div className="mt-2 border-t pt-2">
      <div className="grid grid-cols-3 gap-1">
        {lignes.map(([libelle, montant]) => (
          <div key={libelle} className="min-w-0">
            <p className="typo-micro uppercase tracking-wider text-muted-foreground">{libelle}</p>
            {/* Un montant ne se tronque jamais : s'il ne tient pas, il passe
                à la ligne. */}
            <p className="text-xs xl:text-sm font-bold text-foreground tabular-nums [overflow-wrap:anywhere]">
              {montantCompact(montant)}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
