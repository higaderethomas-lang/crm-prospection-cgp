import * as React from "react";
import * as TabsPrimitive from "@radix-ui/react-tabs";

import { cn } from "@/lib/utils";

const Tabs = TabsPrimitive.Root;

type Debord = "gauche" | "droite" | "deux" | null;

/**
 * Le côté par où la barre a encore des onglets à montrer. La capsule défile
 * sans barre de défilement visible : à 390 px, les derniers onglets
 * s'arrêtaient au bord, coupés en plein mot, sans rien qui dise qu'il restait à faire glisser.
 * Le bord qui cache quelque chose s'estompe, l'autre reste net ; une barre
 * qui tient dans sa largeur ne change pas.
 */
function useDebordHorizontal(element: React.RefObject<HTMLDivElement | null>): Debord {
  const [debord, setDebord] = React.useState<Debord>(null);
  React.useEffect(() => {
    const el = element.current;
    if (!el) return;
    const mesurer = () => {
      const gauche = el.scrollLeft > 1;
      const droite = el.scrollWidth - el.clientWidth - el.scrollLeft > 1;
      setDebord(gauche && droite ? "deux" : droite ? "droite" : gauche ? "gauche" : null);
    };
    mesurer();
    el.addEventListener("scroll", mesurer, { passive: true });
    window.addEventListener("resize", mesurer);
    const observateur = new ResizeObserver(mesurer);
    observateur.observe(el);
    return () => {
      el.removeEventListener("scroll", mesurer);
      window.removeEventListener("resize", mesurer);
      observateur.disconnect();
    };
  }, [element]);
  return debord;
}


/**
 * La pastille de l'onglet actif GLISSE : elle sautait d'un onglet à l'autre alors que le
 * `ControleSegmente` glisse déjà. Même geste, même durée (200 ms), même
 * courbe. Une seule pastille, posée sous les onglets, que l'on déplace aux
 * mesures de l'onglet actif (`offsetLeft`, `offsetTop`, largeur, hauteur) :
 * elle suit donc aussi une barre en grille ou qui défile.
 *
 * Tant que rien n'est mesuré (premier rendu, jsdom, aucun onglet actif), la
 * barre garde l'ancien rendu : chaque onglet actif porte son propre fond.
 * `data-glisse` bascule les onglets sur la pastille une fois celle-ci posée.
 */
function usePastille(
  liste: React.RefObject<HTMLDivElement | null>,
  pastille: React.RefObject<HTMLSpanElement | null>,
  active: boolean,
): boolean {
  const [posee, setPosee] = React.useState(false);
  React.useLayoutEffect(() => {
    const el = liste.current;
    const p = pastille.current;
    if (!active || !el || !p) return;
    let dejaPosee = false;
    const poser = (glisser: boolean) => {
      const onglet = el.querySelector<HTMLElement>('[role="tab"][data-state="active"]');
      if (!onglet || onglet.offsetWidth === 0) {
        dejaPosee = false;
        setPosee(false);
        return;
      }
      // Première pose et redimensionnement : la pastille se place sans
      // trajet, sinon elle traverserait la barre depuis le coin.
      const sec = !glisser || !dejaPosee;
      if (sec) p.style.transition = "none";
      p.style.transform = `translate(${onglet.offsetLeft}px, ${onglet.offsetTop}px)`;
      p.style.width = `${onglet.offsetWidth}px`;
      p.style.height = `${onglet.offsetHeight}px`;
      if (sec) {
        void p.offsetWidth;
        p.style.transition = "";
      }
      dejaPosee = true;
      setPosee(true);
    };
    poser(false);
    const tailles = new ResizeObserver(() => poser(false));
    tailles.observe(el);
    // Rappelé à chaque mutation : un onglet monté après coup (réservé à
    // l'admin, par exemple) est suivi lui aussi. `observe` sur un
    // élément déjà suivi ne fait rien.
    const suivreOnglets = () =>
      el.querySelectorAll('[role="tab"]').forEach((onglet) => tailles.observe(onglet));
    suivreOnglets();
    const mutations = new MutationObserver(() => {
      suivreOnglets();
      poser(true);
    });
    mutations.observe(el, { attributes: true, attributeFilter: ["data-state"], subtree: true, childList: true });
    return () => {
      mutations.disconnect();
      tailles.disconnect();
    };
  }, [liste, pastille, active]);
  return active && posee;
}

const TabsList = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.List>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.List> & {
    /** Les barres qui peignent elles-mêmes leur onglet actif (fond plein)
     *  gardent ce fond : pas de pastille dessous. */
    sansPastille?: boolean;
  }
>(({ className, sansPastille = false, children, ...props }, ref) => {
  const interne = React.useRef<HTMLDivElement | null>(null);
  const pastille = React.useRef<HTMLSpanElement | null>(null);
  const debord = useDebordHorizontal(interne);
  const glisse = usePastille(interne, pastille, !sansPastille);
  const poser = React.useCallback(
    (noeud: HTMLDivElement | null) => {
      interne.current = noeud;
      if (typeof ref === "function") ref(noeud);
      else if (ref) ref.current = noeud;
    },
    [ref],
  );
  return (
    // Capsule segmentée de verre :
    // la barre d'onglets carrée sur fond muted devient une pilule translucide
    // floutée, cerclée du liseré blanc. Hauteur inchangée : la géométrie des
    // écrans ne bouge pas.
    <TabsPrimitive.List
      ref={poser}
      data-debord={debord ?? undefined}
      data-glisse={glisse ? "" : undefined}
      className={cn(
        "group/onglets relative",
        // **La capsule défile plutôt que de déborder** : à
        // 375 px, trois onglets font 405 px et le dernier sortait de l'écran
        // sans que rien ne puisse aller le chercher - la page, elle, ne défile
        // pas horizontalement. `max-w-full` la borne au conteneur, le
        // défilement rend le dernier onglet atteignable, et rien ne change dès
        // que la barre tient dans la largeur.
        //
        // `justify-start` et non `justify-center` : centrée, une barre plus large que
        // son cadre débordait des
        // deux côtés, et le défilement ne rattrape que le côté droit ; à
        // 390 px, l'onglet Leads du CRM était à x = -170. La capsule est en
        // `inline-flex`, sa largeur est celle de ses onglets : le centrage
        // n'avait d'effet que dans ce cas-là.
        "inline-flex h-10 max-w-full items-center justify-start overflow-x-auto rounded-full border border-[color:var(--verre-bord)] bg-card/40 p-1 text-muted-foreground shadow-sm backdrop-blur-md solide:bg-card solide:backdrop-blur-none [scrollbar-width:none] [&::-webkit-scrollbar]:hidden",
        "data-[debord=droite]:[mask-image:linear-gradient(to_right,#000_calc(100%_-_2.5rem),transparent)]",
        "data-[debord=gauche]:[mask-image:linear-gradient(to_left,#000_calc(100%_-_2.5rem),transparent)]",
        "data-[debord=deux]:[mask-image:linear-gradient(to_right,transparent,#000_2.5rem,#000_calc(100%_-_2.5rem),transparent)]",
        className,
      )}
      {...props}
    >
      {!sansPastille && (
        <span
          ref={pastille}
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute left-0 top-0 rounded-full bg-card/90 shadow-sm motion-safe:transition-[transform,width,height] motion-safe:duration-200 motion-safe:ease-out",
            !glisse && "hidden",
          )}
        />
      )}
      {children}
    </TabsPrimitive.List>
  );
});
TabsList.displayName = TabsPrimitive.List.displayName;

const TabsTrigger = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.Trigger>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger>
>(({ className, ...props }, ref) => (
  /* `active:bg-card/60` : l'onglet répond dès l'appui, avant
     que Radix ne le sélectionne ; au toucher, il n'y avait pas de survol
     pour l'annoncer. */
  <TabsPrimitive.Trigger
    ref={ref}
    className={cn(
      "relative inline-flex items-center justify-center whitespace-nowrap rounded-full px-3 py-1.5 text-sm font-medium ring-offset-background transition-colors duration-150 active:bg-card/60 data-[state=active]:bg-card/90 data-[state=active]:text-foreground data-[state=active]:shadow-sm group-data-[glisse]/onglets:data-[state=active]:bg-transparent group-data-[glisse]/onglets:data-[state=active]:shadow-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50",
      className,
    )}
    {...props}
  />
));
TabsTrigger.displayName = TabsPrimitive.Trigger.displayName;

const TabsContent = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Content>
>(({ className, ...props }, ref) => (
  <TabsPrimitive.Content
    ref={ref}
    className={cn(
      "mt-2 ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
      className,
    )}
    {...props}
  />
));
TabsContent.displayName = TabsPrimitive.Content.displayName;

export { Tabs, TabsList, TabsTrigger, TabsContent };
