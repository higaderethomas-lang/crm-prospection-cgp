/**
 * LA FRAPPE EN COURS : un calcul qui dépend d'un
 * champ ne se lit pas pendant qu'on le tape (-26,7 % affiché pendant la frappe
 * de la valorisation d'une assurance-vie). `signaler(cle)` à chaque frappe
 * d'un champ qui nourrit le calcul ; `relacher` quand le champ perd le focus
 * (posé sur le conteneur : `onBlur` remonte de chaque champ). Entre les deux,
 * `enFrappe(cle)` est vrai et le calcul se tait.
 *
 * Une clé par groupe de champs (le rang d'une ligne de placement) : réutilisable
 * telle quelle dans une fenêtre de saisie.
 */
import { useCallback, useState } from "react";

export function useFrappeEnCours<Cle>() {
  const [enCours, setEnCours] = useState<{ cle: Cle } | null>(null);
  const signaler = useCallback((cle: Cle) => setEnCours({ cle }), []);
  const relacher = useCallback(() => setEnCours(null), []);
  const enFrappe = (cle: Cle) => enCours !== null && enCours.cle === cle;
  return { signaler, relacher, enFrappe };
}
