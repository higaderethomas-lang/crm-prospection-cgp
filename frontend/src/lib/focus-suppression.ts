/**
 * LE FOCUS APRÈS LA SUPPRESSION D'UN ACTIF : il va à la ligne qui prend la
 * place de la supprimée (la suivante), sinon au bouton « Ajouter » du bloc
 * (`data-ajouter`), plutôt que de retomber sur le `body`. La place (le bloc, le
 * rang) se lit AVANT la suppression, la cible après le rendu. Partagé par la
 * corbeille de la ligne (`LigneActif`) et celle de la fenêtre (`FenetreActif`).
 */
export type PlaceDeLigne = { bloc: Element; rang: number };

/** La place de la ligne d'identifiant `id` dans son bloc (sa carte), `null` hors d'un bloc. */
export function placeDeLaLigne(id: string): PlaceDeLigne | null {
  const ligne = document.getElementById(id)?.closest("[data-ligne]");
  const bloc = ligne?.closest(".marque-card") ?? ligne?.parentElement;
  if (!ligne || !bloc) return null;
  return { bloc, rang: [...bloc.querySelectorAll("[data-ligne]")].indexOf(ligne) };
}

/** Pose le focus ; `true` s'il a trouvé où. */
export function focaliserApresSuppression(place: PlaceDeLigne | null): boolean {
  if (!place) return false;
  const suivante = place.bloc.querySelectorAll("[data-ligne]")[place.rang]?.querySelector<HTMLElement>("[role=button]");
  const cible = suivante ?? place.bloc.querySelector<HTMLElement>("[data-ajouter]");
  if (!cible) return false;
  cible.focus({ preventScroll: true });
  return true;
}
