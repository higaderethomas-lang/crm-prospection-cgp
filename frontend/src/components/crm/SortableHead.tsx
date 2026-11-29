import type { ReactNode } from "react";
import { TableHead } from "@/components/ui/table";
import { ArrowUpDown, ArrowUp, ArrowDown } from "lucide-react";
import { cn } from "@/lib/utils";

type SortDir = "asc" | "desc";
export type SortState = { key: string; dir: SortDir } | null;

export function SortableHead({
  label, sortKey, sort, setSort, className, align = "left", icone,
}: {
  label: string;
  /** Un pictogramme à la place de l'intitulé, qui reste le nom accessible et
   *  l'infobulle : la colonne des initiales du conseiller (« Tous les leads »)
   *  ne doit pas sa largeur à son intitulé. */
  icone?: ReactNode;
  sortKey: string;
  sort: SortState;
  setSort: (s: SortState) => void;
  className?: string;
  align?: "left" | "right";
}) {
  const active = sort?.key === sortKey;
  const dir = active ? sort!.dir : null;
  const toggle = () => {
    if (!active) setSort({ key: sortKey, dir: "asc" });
    else if (dir === "asc") setSort({ key: sortKey, dir: "desc" });
    else setSort(null);
  };
  // `whitespace-nowrap` : un intitulé de colonne tient sur UNE
  // ligne. « Dernière action » casserait en deux et déséquilibrait la rangée
  // d'entête. La colonne s'élargit, le mot ne se coupe pas.
  //
  // `align="right"` POSE `text-right` SUR LE `th`, et pas seulement un
  // `ml-auto` sur le bouton : le `ml-auto` seul ne pousse rien, une cellule
  // de tableau n'est pas une boîte flex. Un nombre se
  // lit au bord droit de sa colonne, EN-TÊTE COMPRISE : sans le `th`, le titre
  // reste à gauche au-dessus de chiffres cadrés à droite.
  //
  // Un écran peut rendre le retour à la ligne (`className="whitespace-normal"`)
  // quand la place manque ; le bouton suit
  // alors l'alignement du `th` (`[text-align:inherit]`), sans quoi un
  // intitulé sur deux lignes se centrerait, un bouton l'étant par défaut.
  return (
    <TableHead className={cn("whitespace-nowrap", align === "right" && "text-right", className)}>
      <button
        type="button"
        onClick={toggle}
        title={icone ? label : undefined}
        className={cn(
          "inline-flex items-center gap-1 select-none [text-align:inherit] hover:text-foreground transition-colors",
          active ? "text-foreground font-medium" : "text-muted-foreground"
        )}
      >
        {icone ? <>{icone}<span className="sr-only">{label}</span></> : <span>{label}</span>}
        {dir === "asc" ? <ArrowUp className="h-3 w-3" /> :
         dir === "desc" ? <ArrowDown className="h-3 w-3" /> :
         <ArrowUpDown className="h-3 w-3 opacity-50" />}
      </button>
    </TableHead>
  );
}
