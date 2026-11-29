/**
 * Le foyer d'une personne, partagé par les deux écrans qui
 * le montrent : la carte « Situation familiale » du bilan et le bandeau de
 * bascule en tête de fiche.
 *
 * Extrait de FoyerSituationFamiliale : deux composants lisent
 * désormais le même foyer, la clé de cache ne peut pas vivre dans l'un
 * d'eux. Une seule clé = un rattachement fait dans la carte rafraîchit le
 * bandeau du haut sans rien recharger.
 */
import { createContext, useContext } from "react";
import { QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";

import { etatFoyer } from "@/lib/api-base-client";

const cleFoyer = (personneId: string) =>
  ["personnes", personneId, "foyer"] as const;

export function useFoyer(personneId: string) {
  return useQuery({
    queryKey: cleFoyer(personneId),
    queryFn: () => etatFoyer(personneId),
  });
}

/**
 * Ce qu'un rattachement, une création de conjoint, un choix de bilan ou un
 * détachement périment.
 *
 * **La fiche patrimoniale en fait partie, et c'est le point** : ces quatre gestes changent le bilan que le serveur SERT à
 * chaque membre, sans qu'une seule fiche ait été touchée. L'écran gardait
 * le sien (`staleTime: Infinity`), la sauvegarde automatique le renvoyait à
 * la frappe suivante, et le `PUT` remplaçant intégralement, le
 * bilan du couple partait avec. Trois gestes ordinaires, un patrimoine
 * effacé.
 *
 * Toutes les fiches en cache, pas seulement celle d'où part le geste : le
 * second membre n'est pas toujours connu ici (celui qu'on rattache, celui
 * qu'on détache, celui qu'un autre écran vient de rattacher), et c'est
 * précisément la fiche de l'AUTRE qui écrase. Elles se comptent sur les
 * doigts d'une main (celles qu'on a ouvertes), et seule la fiche montée se
 * recharge tout de suite : les autres se rechargeront à leur prochaine
 * ouverture, ce qui est exactement le trou de la bascule.
 *
 * Le verrou optimiste du `PUT` reste la seconde barrière : une
 * invalidation ne protège que les onglets de ce navigateur.
 */
export function invaliderFoyer(qc: QueryClient): void {
  // `["personnes", id, ...]` : l'état du foyer des deux membres, et le
  // bilan conservé que la carte de la section Patrimoine relit.
  void qc.invalidateQueries({ queryKey: ["personnes"] });
  // `["fiche-patrimoniale", id]` : le bilan servi, des deux membres.
  void qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
  // La Base client, dont la tuile compte les foyers.
  void qc.invalidateQueries({ queryKey: ["base-client"] });
}

/** Prévenu d'un geste de foyer fait depuis l'écran qui le pose (la fiche
 *  client) : c'est le seul moment où cet écran accepte de changer la fiche
 *  qu'il montre. */
export const GesteFoyerContext = createContext<(() => void) | null>(null);

export function useInvaliderFoyer() {
  const qc = useQueryClient();
  const surGeste = useContext(GesteFoyerContext);
  return () => {
    surGeste?.();
    invaliderFoyer(qc);
  };
}
