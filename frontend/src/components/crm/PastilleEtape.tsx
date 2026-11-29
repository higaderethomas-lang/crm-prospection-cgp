/**
 * Pastille d'une étape du pipe : libellé court du kanban et point de la
 * couleur d'étape unifiée (lib/pipe). La liste Prospects
 * affichait le libellé complet quand le kanban affichait le court, avec
 * une couleur à elle : une seule source désormais.
 */
import { couleurEtape, libelleCourtEtape } from "@/lib/pipe";
import type { EtapeOpportunite } from "@/lib/api-types";

export function PastilleEtape({ etape }: { etape: EtapeOpportunite }) {
  return (
    <span className="marque-badge marque-badge-info text-xs inline-flex items-center gap-1.5">
      <span
        className="h-2 w-2 rounded-full shrink-0"
        style={{ background: couleurEtape(etape) }}
        aria-hidden="true"
      />
      {libelleCourtEtape(etape)}
    </span>
  );
}
