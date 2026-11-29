/**
 * Les gestes de mouvement déclenchés à la main (modèles de transitions.dev
 * adaptées à la charte).
 *
 * Ce qui tient en CSS reste en CSS (`index.css`, bloc « Passe animations »).
 * Ici vivent les deux cas qui se REJOUENT ou se décident à l'exécution : la
 * secousse d'un champ refusé, et le fondu d'un contenu qui prend la place
 * d'un squelette. Les deux passent par `Element.animate` : rien à nettoyer,
 * pas de classe à retirer, et jsdom, qui ne l'implémente pas, les ignore.
 *
 * Sous `prefers-reduced-motion`, aucun des deux ne joue.
 */

function mouvementReduit(): boolean {
  return typeof window !== "undefined"
    && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const peutAnimer = (el: Element | null): el is HTMLElement =>
  !!el && typeof (el as HTMLElement).animate === "function" && !mouvementReduit();

/** Courbe de sortie forte, celle de `animate-fade-in` (tailwind.config). */
const SORTIE = "cubic-bezier(0.23, 1, 0.32, 1)";

/**
 * Le « non » d'un champ refusé : 6 px à droite, 6 px à gauche, 4 px, repos,
 * en 280 ms (modèle Error state shake). Rejouable : chaque appel repart de
 * zéro, un deuxième refus secoue comme le premier.
 */
export function secouer(el: Element | null): void {
  if (!peutAnimer(el)) return;
  el.animate(
    [
      { transform: "translateX(0)", easing: SORTIE, offset: 0 },
      { transform: "translateX(6px)", easing: SORTIE, offset: 0.2857 },
      { transform: "translateX(-6px)", easing: SORTIE, offset: 0.5714 },
      { transform: "translateX(4px)", easing: SORTIE, offset: 0.7857 },
      { transform: "translateX(0)", offset: 1 },
    ],
    { duration: 280 },
  );
}

/** La courbe et la durée de l'offre d'annulation (`offre-arrive`, index.css) :
 *  la ligne se replie pendant que le bandeau s'ouvre, au même pas. */
const REPLI_MS = 250;
const REPLI_COURBE = "cubic-bezier(0.4, 0, 0.2, 1)";
/** Images d'attente du rendu qui retire la ligne, avant de renoncer. */
const IMAGES_MAX = 4;

/** La copie inerte d'une ligne, et l'élément qui se replie. Une ligne de
 *  tableau ne se replie pas en hauteur : sa copie se range dans une ligne
 *  d'une seule cellule, autour d'une boîte qui, elle, se replie. */
function fantomeDe(ligne: HTMLElement): { racine: HTMLElement; boite: HTMLElement } {
  const copie = ligne.cloneNode(true) as HTMLElement;
  copie.removeAttribute("id");
  copie.querySelectorAll("[id]").forEach((n) => n.removeAttribute("id"));
  if (!(ligne instanceof HTMLTableRowElement)) return { racine: copie, boite: copie };
  const cellules = Array.from(ligne.cells);
  Array.from((copie as HTMLTableRowElement).cells).forEach((c, k) => {
    c.style.width = `${cellules[k].getBoundingClientRect().width}px`;
  });
  const table = document.createElement("table");
  table.style.cssText = `width:${ligne.getBoundingClientRect().width}px;table-layout:fixed;border-collapse:collapse`;
  table.append(document.createElement("tbody"));
  table.tBodies[0].append(copie);
  const boite = document.createElement("div");
  boite.append(table);
  const cellule = document.createElement("td");
  cellule.colSpan = cellules.reduce((n, c) => n + c.colSpan, 0);
  cellule.style.padding = "0";
  cellule.append(boite);
  const racine = document.createElement("tr");
  racine.append(cellule);
  return { racine, boite };
}

/** Les replis en cours : « Annuler » les termine avant de rendre la ligne,
 *  sinon la ligne revenue et sa copie qui se replie se verraient côte à côte. */
const replisEnCours = new Set<Animation>();

export function finirReplis(): void {
  replisEnCours.forEach((anim) => anim.finish());
}

/** Les enfants réels d'une liste, sans les copies qui s'y replient. */
const reels = (parent: Element) =>
  Array.from(parent.children).filter((e) => !e.hasAttribute("data-fantome"));

/**
 * Le repli d'une ligne supprimée (modèle Delete row). À appeler dans le
 * clic de la corbeille, AVANT de retirer la
 * ligne de l'état : `replierLigne(e.currentTarget)`. La ligne est l'ancêtre
 * `[data-ligne]` du bouton.
 *
 * L'état ne change pas de pas : la ligne en part tout de suite, comme avant
 * (l'enregistrement, l'annulation et le recalage des rangs n'en savent rien).
 * Une copie inerte, posée à sa place une fois le rendu fait, se replie en
 * 250 ms puis s'en va : les lignes suivantes remontent au lieu de sauter.
 *
 * Le rendu est reconnu à la liste qui compte une ligne `[data-ligne]` de
 * moins ; sans cela (la liste vit ailleurs, la suppression a été refusée),
 * rien n'est posé. Quand la liste entière laisse place à son état vide (un
 * tableau remplacé par « Aucune dette. »), la copie n'a plus où se poser :
 * pas de repli, la phrase vide prend la place d'un coup.
 */
export function replierLigne(depuis: Element | null): void {
  const ligne = depuis?.closest("[data-ligne]");
  if (!(ligne instanceof HTMLElement) || !peutAnimer(ligne)) return;
  const parent = ligne.parentElement;
  if (!parent) return;
  const compterLignes = () => parent.querySelectorAll(":scope > [data-ligne]").length;
  const lignesAvant = compterLignes();
  /* Le voisin d'avant peut être une copie qui se replie encore (deux
     suppressions rapides) : la nouvelle se pose après elle, ou, si elle est
     partie entre-temps, après la ligne réelle qui la précédait. */
  const voisin = ligne.previousElementSibling;
  let precedentReel = voisin;
  while (precedentReel?.hasAttribute("data-fantome")) precedentReel = precedentReel.previousElementSibling;
  const rang = reels(parent).indexOf(ligne);
  /* Mesuré tout de suite : le style calculé est vivant, et la ligne sera
     démontée ou réécrite au rendu qui suit. */
  const style = getComputedStyle(ligne);
  const depart = {
    height: `${ligne.offsetHeight}px`, opacity: "1",
    marginTop: style.marginTop, marginBottom: "0px",
    paddingTop: style.paddingTop, paddingBottom: style.paddingBottom,
    borderTopWidth: style.borderTopWidth, borderBottomWidth: style.borderBottomWidth,
  };
  const margeLigne = parseFloat(style.marginTop) || 0;
  const styleParent = getComputedStyle(parent);
  const ecart = /flex|grid/.test(styleParent.display) ? parseFloat(styleParent.rowGap) || 0 : 0;
  const { racine, boite } = fantomeDe(ligne);
  racine.removeAttribute("data-ligne");
  racine.setAttribute("data-fantome", "");
  racine.setAttribute("aria-hidden", "true");
  racine.setAttribute("inert", "");
  racine.style.pointerEvents = "none";
  boite.style.overflow = "hidden";

  let images = 0;
  const poser = () => {
    if (!parent.isConnected) return;
    if (compterLignes() >= lignesAvant && ligne.isConnected) {
      if (++images < IMAGES_MAX) requestAnimationFrame(poser);
      return;
    }
    const ancre = [voisin, precedentReel].find((e) => e?.parentElement === parent);
    const apres = ancre ? ancre.nextSibling : reels(parent)[rang] ?? null;
    parent.insertBefore(racine, apres);
    /* La copie finit à zéro, marges comprises : la ligne qui la suit doit être
       déjà là où elle sera sans elle. En tête de liste, cette suivante porte
       une marge (`space-y`) qu'elle perdra au départ de la copie : la copie
       la rend d'avance. Sans suivante, c'est l'écart avant la copie qui part. */
    const suivante = racine.nextElementSibling;
    const margeSuivante = suivante ? parseFloat(getComputedStyle(suivante).marginTop) || 0 : 0;
    const fin = suivante
      ? { marginTop: "0px", marginBottom: `${margeLigne - margeSuivante - ecart}px` }
      : { marginTop: `${racine.previousElementSibling ? -ecart : 0}px`, marginBottom: "0px" };
    const anim = boite.animate(
      [
        depart,
        {
          height: "0px", opacity: "0", ...fin,
          paddingTop: "0px", paddingBottom: "0px",
          borderTopWidth: "0px", borderBottomWidth: "0px",
        },
      ],
      { duration: REPLI_MS, easing: REPLI_COURBE, fill: "forwards" },
    );
    replisEnCours.add(anim);
    anim.onfinish = anim.oncancel = () => {
      replisEnCours.delete(anim);
      racine.remove();
    };
  };
  requestAnimationFrame(poser);
}

/* L'heure du dernier squelette démonté. `Skeleton` la note à son démontage
   (nettoyage d'effet de mise en page : il passe AVANT la pose des refs du
   même rendu), le contenu qui arrive la lit depuis sa ref. */
let dernierSqueletteDemonte = -Infinity;

export function noterSqueletteDemonte(): void {
  dernierSqueletteDemonte = performance.now();
}

/** Au-delà, le contenu ne remplace pas un squelette : il arrive seul. */
const FENETRE_REMPLACEMENT_MS = 150;

/**
 * À poser en `ref` sur la racine d'un contenu qui succède à un squelette :
 * `<div ref={fondreApresSquelette}>`. Le contenu monte en 300 ms au lieu de
 * remplacer les blocs gris d'un coup (modèle Skeleton reveal).
 *
 * Il ne joue QUE si un squelette vient de partir : une fiche servie par le
 * cache s'affiche sans fondu, sinon chaque retour sur une page déjà vue
 * clignoterait. L'heure est commune à tous les squelettes de l'application :
 * quitter une page encore en chargement pour une fiche en cache joue donc le
 * fondu aussi (un changement de page, accepté). Opacité seule, sans le flou
 * du modèle : un `filter` sur une page entière la repeint à chaque image
 * et déplace le repère de ses éléments `fixed`.
 */
export function fondreApresSquelette(el: Element | null): void {
  if (!peutAnimer(el)) return;
  if (performance.now() - dernierSqueletteDemonte > FENETRE_REMPLACEMENT_MS) return;
  el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 300, easing: "ease-in-out" });
}
