import type { ComponentProps } from "react";

import { RendezVousSection } from "@/components/crm/RendezVousSection";
import { useFichePropre } from "@/components/crm/foyer/EtatCivilMembre";

/** Les rendez-vous d'une personne, avec SON conseiller : connu
 *  (`conseillerConnu`, la fiche chargée) ou lu sur sa ligne propre. */
export function RendezVousDuMembre({ conseillerConnu, ...props }: Omit<ComponentProps<typeof RendezVousSection>, "conseillerId"> & {
  conseillerConnu: string | null | undefined;
}) {
  const propre = useFichePropre(props.personneId, conseillerConnu === undefined);
  return (
    <RendezVousSection
      {...props}
      conseillerId={conseillerConnu !== undefined ? conseillerConnu : propre.data?.personne.conseiller_id ?? null}
    />
  );
}
