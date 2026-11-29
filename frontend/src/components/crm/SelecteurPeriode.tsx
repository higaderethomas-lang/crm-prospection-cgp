/**
 * Sélecteur de période segmenté « à la Apple », composant partagé
 * (Analytics, onglet Leads du CRM). Chip blanc surélevé sur piste
 * neutre, transitions 150 ms.
 *
 * `avecTout` : un segment « Tout » en tête, sans borne, pour
 * « CRM & prospection », où la période filtre aussi les listes.
 */
import { cn } from "@/lib/utils";
import type { PeriodeCrm } from "@/lib/analytics";
import type { Granularite } from "@/lib/api-types";

const SEGMENTS: { valeur: PeriodeCrm; libelle: string }[] = [
  { valeur: "tout", libelle: "Tout" },
  { valeur: "annee", libelle: "Année" },
  { valeur: "mois", libelle: "Mois" },
  { valeur: "semaine", libelle: "Semaine" },
  { valeur: "jour", libelle: "Jour" },
];

export function SelecteurPeriode<T extends PeriodeCrm = Granularite>({
  segment, actif = true, onSegment, avecTout = false,
}: {
  segment: T;
  /** Faux quand une plage personnalisée est active : aucun segment allumé. */
  actif?: boolean;
  onSegment: (s: T) => void;
  /** Ajoute « Tout » ; `T` doit alors l'accepter (`PeriodeCrm`). */
  avecTout?: boolean;
}) {
  const segments = avecTout ? SEGMENTS : SEGMENTS.filter((s) => s.valeur !== "tout");
  return (
    <div role="group" aria-label="Période" className="inline-flex items-center rounded-full bg-muted p-1">
      {segments.map((s) => (
        <button
          key={s.valeur}
          type="button"
          aria-pressed={actif && segment === s.valeur}
          onClick={() => onSegment(s.valeur as T)}
          className={cn(
            "px-3 py-1 text-xs font-medium rounded-full transition-colors duration-150",
            actif && segment === s.valeur
              ? "bg-card text-foreground shadow-sm"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {s.libelle}
        </button>
      ))}
    </div>
  );
}
