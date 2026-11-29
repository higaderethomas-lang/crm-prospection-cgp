/**
 * UNE JAUGE : ce qui est consommé d'un plafond, et ce
 * qu'il reste. Donations et plafonnement des niches fiscales la partagent.
 */
import { euros } from "@/lib/formats";

/** `reste` nomme ce qui n'est pas consommé : « reste » pour un plafond, « non investi »
 *  pour la part du patrimoine financier à investir. */
export function Jauge({ libelle, consomme, plafond, reste = "reste" }: {
  libelle: string; consomme: number; plafond: number; reste?: string;
}) {
  const part = plafond > 0 ? Math.min(consomme / plafond, 1) * 100 : 0;
  const depasse = consomme > plafond;
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
        <span className="font-medium">{libelle}</span>
        <span className={`tabular-nums ${depasse ? "text-destructive" : "text-muted-foreground"}`}>
          {euros(consomme)} sur {euros(plafond)}, {reste} {euros(Math.max(plafond - consomme, 0))}
        </span>
      </div>
      <div
        role="progressbar" aria-label={libelle} aria-valuemin={0} aria-valuemax={plafond}
        aria-valuenow={Math.min(consomme, plafond)} className="h-2 overflow-hidden rounded-full bg-muted"
      >
        <div className={`h-full ${depasse ? "bg-destructive" : "bg-accent"}`} style={{ width: `${part}%` }} />
      </div>
    </div>
  );
}
