/**
 * L'état LCB-FT d'une personne : une requête pour la fiche entière,
 * lue par le bloc client de l'enveloppe Conformité client (onglet Dossier
 * réglementaire).
 */
import { useQuery } from "@tanstack/react-query";
import { lireDefinitionLcbft, lireEtatLcbft } from "@/lib/api-lcbft";

export const clesLcbft = (personneId: string) =>
  ["personne", personneId, "lcbft"] as const;

export function useEtatLcbft(personneId: string) {
  return useQuery({
    queryKey: clesLcbft(personneId),
    queryFn: () => lireEtatLcbft(personneId),
    enabled: personneId !== "",
  });
}

/** Le référentiel ne change qu'avec un déploiement : lu une fois. */
export function useDefinitionLcbft(actif = true) {
  return useQuery({
    queryKey: ["referentiel", "questionnaire-lcbft"],
    queryFn: lireDefinitionLcbft,
    staleTime: Infinity,
    enabled: actif,
  });
}
