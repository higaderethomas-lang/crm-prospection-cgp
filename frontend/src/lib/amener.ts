/** Amène un élément sous les yeux et l'entoure 2,5 s : la cible d'un clic sur
 *  une erreur (le message dit où corriger, l'écran y conduit). Sans élément,
 *  ne fait rien. `focus` donne aussi le focus (champ, bouton). */
export function amener(element: Element | null | undefined, { focus = false } = {}): void {
  if (!(element instanceof HTMLElement)) return;
  // `scroll-behavior` de index.css ne s'applique pas à un appel JS : garde ici.
  const sansMouvement = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  element.scrollIntoView({ block: "center", behavior: sansMouvement ? "auto" : "smooth" });
  if (focus) element.focus({ preventScroll: true });
  const classes = ["ring-2", "ring-accent", "rounded-lg"];
  element.classList.add(...classes);
  window.setTimeout(() => element.classList.remove(...classes), 2500);
}
