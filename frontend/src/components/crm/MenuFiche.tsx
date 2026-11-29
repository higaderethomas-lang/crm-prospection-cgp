/**
 * Le menu latéral d'une fiche, et le sélecteur qui le remplace sous `lg`.
 *
 * Extrait de `FicheClient` pour que la fiche société ait le MÊME : la fiche
 * entreprise est construite comme une fiche personne physique, onglets à
 * gauche.
 *
 * IL PORTE LES DEUX RENDUS, et c'est le point : ils doivent dire la même
 * chose. Séparés, ils divergent au premier ajout de section, et une entrée
 * devient inatteignable sur un écran étroit sans que personne le voie.
 *
 * Le badge est un RENDU de l'appelant et non une donnée : les deux pastilles
 * de la fiche client (pièces reçues, parcours réglementaire incomplet)
 * tiennent à des requêtes qui n'ont rien à faire dans un menu.
 */
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { useLayoutEffect, useRef, useState } from "react";

export type EntreeMenu<T extends string> = {
  id: T;
  label: string;
  icon: React.ElementType;
  group: string;
};

/*
 * LA FICHE SUR `lg` : LE BANDEAU EN HAUT (nom du client, retour au pipe),
 * PUIS, SOUS UNE LIGNE, LE MENU À GAUCHE DU CONTENU, aux entrées espacées.
 *
 * - `GRILLE_FICHE` va sur le conteneur de la fiche : ses enfants directs
 *   (compte rendu, en-tête) prennent toute la largeur.
 * - `RANGEE_FICHE` va sur la rangée menu + contenu : empilée sous `lg`, elle se
 *   fond dans la grille au-dessus (`contents`) ; le menu (`MenuFiche`) s'y
 *   place à gauche, le contenu (`lg:col-start-2`) à droite.
 * Sous `lg`, rien ne change : en-tête, sélecteur de section, contenu.
 */
export const GRILLE_FICHE =
  "lg:grid lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-x-8 lg:[&>*]:col-span-2";
export const RANGEE_FICHE = "flex flex-col gap-6 lg:contents";

/*
 * DES LIGNES FIXES, ET PAS DE DÉFILEMENT DANS LE MENU : pas de barre de
 * défilement propre, on descend la page pour atteindre Drive.
 * Le menu garde sa hauteur entière (36 px par entrée, 16 entre groupes, de la
 * place sous Drive ; 40 et 24 px étaient trop écartés) et défile AVEC LA PAGE.
 * Plus haut que l'écran, il colle
 * par le bas : on descend la page jusqu'à voir Drive, puis il reste là, Drive
 * en vue, le long du contenu. Plus court que l'écran, il colle en haut.
 */
export function decalageCollant(nav: HTMLElement, cadre: HTMLElement): number {
  const style = getComputedStyle(cadre);
  const gouttieres = (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
  return Math.min(0, Math.floor(cadre.clientHeight - gouttieres - nav.offsetHeight));
}

/** Le cadre qui défile autour de l'élément (`main` de l'AppLayout). */
function cadreQuiDefile(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const { overflowY } = getComputedStyle(p);
    if (overflowY === "auto" || overflowY === "scroll") return p;
  }
  return null;
}

function useDecalageCollant(nav: React.RefObject<HTMLElement>): number {
  const [decalage, setDecalage] = useState(0);
  useLayoutEffect(() => {
    const el = nav.current;
    const cadre = el && cadreQuiDefile(el);
    if (!el || !cadre) return;
    const mesurer = () => setDecalage(decalageCollant(el, cadre));
    mesurer();
    window.addEventListener("resize", mesurer);
    const observateur = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(mesurer);
    observateur?.observe(cadre);
    observateur?.observe(el);
    return () => {
      window.removeEventListener("resize", mesurer);
      observateur?.disconnect();
    };
  }, [nav]);
  return decalage;
}

export function MenuFiche<T extends string>({
  sections, active, onChange, badge, enteteDeGroupe,
}: {
  sections: EntreeMenu<T>[];
  active: T;
  onChange: (id: T) => void;
  badge?: (id: T) => React.ReactNode;
  /** Un rendu à droite du titre d'un groupe (la complétude du bilan). */
  enteteDeGroupe?: (groupe: string) => React.ReactNode;
}) {
  /* L'ordre du tableau fait l'ordre des groupes : un `Set` garde le premier
     passage de chaque valeur, il ne trie pas. */
  const groupes = [...new Set(sections.map((s) => s.group))];
  const nav = useRef<HTMLElement>(null);
  const decalage = useDecalageCollant(nav);
  return (
    /* LA COLONNE S'ÉTIRE sur toute la rangée (pas de `self-start`) : le menu
       y colle tout le long du contenu. */
    <div data-menu-colonne className="lg:col-start-1">
      {/* UNE SEULE PILE : groupes et conteneurs d'entrées en `contents`.
          `top` : 0, ou négatif quand le menu dépasse l'écran (il colle alors
          par le bas, Drive en vue). `pb-8` : la place sous Drive. */}
      <nav
        ref={nav}
        data-menu-pile
        className="hidden lg:sticky lg:top-0 lg:flex lg:flex-col lg:pb-8"
        style={decalage < 0 ? { top: decalage } : undefined}
      >
        {groupes.map((groupe, i) => (
          <div key={groupe} data-menu-groupe className="contents">
            {/* L'ANNEAU DE COMPLÉTUDE (28 px) DÉBORDE VERS LE HAUT, dans
                l'écart avec le groupe d'avant (`mt-4`), et pas vers le bas :
                centré sur l'intertitre de 16 px, il entrerait de 6 px dans
                « État civil & Famille ». Son bas affleure celui
                de l'intertitre (24 px), le texte de l'entrée est 10 px plus
                bas. */}
            <div
              data-menu-intertitre
              className={`flex h-6 items-center justify-between gap-3 px-3 ${i > 0 ? "mt-4" : ""}`}
            >
              <p className="typo-micro uppercase tracking-widest text-muted-foreground font-medium">
                {groupe}
              </p>
              {enteteDeGroupe && <span data-menu-entete-groupe className="-mt-1 flex">{enteteDeGroupe(groupe)}</span>}
            </div>
            <div data-menu-entrees className="contents">
              {sections.filter((s) => s.group === groupe).map((s) => (
                <button
                  key={s.id}
                  data-menu-entree
                  onClick={() => onChange(s.id)}
                  /* L'entrée SÉLECTIONNÉE est celle qu'on lit : en doré sur
                     son propre fond, elle rendrait 1,89:1 quand les autres
                     tiennent 5,42 - l'élément courant serait le moins lisible
                     du menu. Le repère reste le fond teinté,
                     monté à 15 % pour se détacher, et le texte passe au
                     primaire (12,1:1). */
                  className={`flex h-9 w-full shrink-0 items-center gap-3 rounded-lg px-3 text-sm transition-colors ${active === s.id ? "bg-accent/15 text-primary font-medium" : "text-muted-foreground hover:bg-muted/40 hover:text-foreground"}`}
                >
                  <s.icon className="h-4 w-4 shrink-0" />
                  <span className="truncate text-left">{s.label}</span>
                  {badge?.(s.id)}
                </button>
              ))}
            </div>
          </div>
        ))}
      </nav>

      {/* En colonne sous `lg` : le sélecteur (pleine largeur) et le contenu
          s'empilent, ils ne se partagent pas la ligne : sinon le contenu
          serait écrasé à 2 px en 375 px. */}
      <div className="lg:hidden w-full mb-4">
        <Select value={active} onValueChange={(v) => onChange(v as T)}>
          <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
          <SelectContent>
            {sections.map((s) => (
              <SelectItem key={s.id} value={s.id} className="text-sm">
                {s.group} → {s.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    </div>
  );
}
