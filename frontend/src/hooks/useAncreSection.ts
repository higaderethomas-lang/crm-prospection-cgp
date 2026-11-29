/**
 * L'ancre d'URL suit la NAVIGATION, pas seulement le montage.
 *
 * Les deux fiches à onglets (personne physique, société) résolvent `#section`
 * dans l'initialiseur de leur état : un lien venu d'ailleurs ouvre la bonne
 * section, mais un renvoi POSÉ SUR LA FICHE ELLE-MÊME ne faisait rien -
 * l'ancre changeait, l'initialiseur ne rejoue pas. Un renvoi interne vers
 * une autre section de la fiche ne pouvait donc pas y mener.
 *
 * `location.key` change à CHAQUE navigation, même vers la même adresse :
 * deux clics de suite sur le même renvoi ouvrent la section les deux fois,
 * y compris après un changement d'onglet à la main entre les deux.
 *
 * Une ancre inconnue ne choisit rien (`resoudre` rend `null`) : la section
 * courante reste, elle ne retombe pas sur le défaut.
 */
import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

export function useAncreSection<T>(
  resoudre: (hash: string) => T | null,
  appliquer: (section: T) => void,
): void {
  const { hash, key } = useLocation();
  /* Les deux fonctions sont recréées à chaque rendu de la fiche : les mettre
     en dépendances relancerait l'effet à chaque frappe et rouvrirait la
     section visée sous les doigts du conseiller. La ref garde les
     dernières sans les faire peser. */
  const rappels = useRef({ resoudre, appliquer });
  rappels.current = { resoudre, appliquer };
  useEffect(() => {
    const visee = rappels.current.resoudre(hash);
    if (visee !== null) rappels.current.appliquer(visee);
  }, [hash, key]);
}
