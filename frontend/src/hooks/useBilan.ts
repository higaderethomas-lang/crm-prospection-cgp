/**
 * Le référentiel du bilan patrimonial, lu une fois par session.
 *
 * Il ne change qu'avec un déploiement ou un réglage de cabinet : le relire
 * à chaque ouverture d'onglet ferait un appel par navigation pour la même
 * réponse.
 */
import { useQuery } from "@tanstack/react-query";
import { lireReferentielBilan } from "@/lib/api-bilan";

export const CLE_REFERENTIEL_BILAN = ["referentiel", "bilan"] as const;

export function useReferentielBilan() {
  return useQuery({
    queryKey: CLE_REFERENTIEL_BILAN,
    queryFn: lireReferentielBilan,
    staleTime: Infinity,
  });
}
