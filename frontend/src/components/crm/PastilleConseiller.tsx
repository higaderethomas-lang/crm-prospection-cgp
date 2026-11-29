/**
 * Le conseiller en initiales (« GS »), nom complet au survol : la pastille des
 * cartes du pipe, reprise telle quelle par « Tous les leads » pour que le
 * même conseiller se lise pareil d'une liste à l'autre (mêmes initiales,
 * même teinte).
 */
import { cn } from "@/lib/utils";
import type { RepereConseiller } from "@/lib/pipe";

export function PastilleConseiller({ conseiller, className }: { conseiller: RepereConseiller; className?: string }) {
  return (
    <span
      title={conseiller.nom}
      className={cn("shrink-0 h-6 min-w-6 rounded-full px-1 flex items-center justify-center text-xs font-bold", conseiller.teinte, className)}
    >
      <span aria-hidden="true">{conseiller.initiales}</span>
      <span className="sr-only">Conseiller : {conseiller.nom}</span>
    </span>
  );
}
