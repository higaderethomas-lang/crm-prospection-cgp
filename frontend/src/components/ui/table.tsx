import * as React from "react";

import { cn } from "@/lib/utils";

/* `containerClassName` : classes du conteneur défilant qui
   enveloppe le tableau (hauteur max, bordure...). Sans elle, un écran qui
   devait borner ce conteneur recopiait un `<div>` autour d'un `<table>` brut
   et perdait la marge de bord posée ici. */
const Table = React.forwardRef<
  HTMLTableElement,
  React.HTMLAttributes<HTMLTableElement> & { containerClassName?: string }
>(
  ({ className, containerClassName, ...props }, ref) => (
    <div className={cn("relative w-full overflow-auto", containerClassName)}>
      {/* MARGE DE BORD, 24 px : sans elle, la première et la dernière
          colonne touchaient le bord de leur carte, à 8 ou 12 px
          selon la gouttière de l'écran. Posée ici sur la première et la
          dernière cellule de chaque ligne, elle vaut pour tous les tableaux
          sans toucher la gouttière intérieure que chaque écran règle. Le
          sélecteur ENFANT (`>thead>tr>`) ne traverse pas un tableau imbriqué
          dans une ligne dépliée : celui-ci reçoit la sienne, de son propre
          `<Table>`. */}
      <table
        ref={ref}
        className={cn(
          "w-full caption-bottom text-sm",
          "[&>*>tr>*:first-child]:pl-6 [&>*>tr>*:last-child]:pr-6",
          className,
        )}
        {...props}
      />
    </div>
  ),
);
Table.displayName = "Table";

// `hover:bg-transparent` sur les lignes d'en-tête : le survol de TableRow
// repeignait le thead en gris clair, ce qui effaçait les intitulés des
// tableaux à en-tête foncée (texte clair sur fond clair).
const TableHeader = React.forwardRef<HTMLTableSectionElement, React.HTMLAttributes<HTMLTableSectionElement>>(
  ({ className, ...props }, ref) => (
    <thead ref={ref} className={cn("[&_tr]:border-b [&_tr]:hover:bg-transparent", className)} {...props} />
  ),
);
TableHeader.displayName = "TableHeader";

const TableBody = React.forwardRef<HTMLTableSectionElement, React.HTMLAttributes<HTMLTableSectionElement>>(
  ({ className, ...props }, ref) => (
    <tbody ref={ref} className={cn("[&_tr:last-child]:border-0", className)} {...props} />
  ),
);
TableBody.displayName = "TableBody";

const TableFooter = React.forwardRef<HTMLTableSectionElement, React.HTMLAttributes<HTMLTableSectionElement>>(
  ({ className, ...props }, ref) => (
    <tfoot ref={ref} className={cn("border-t bg-muted/50 font-medium [&>tr]:last:border-b-0", className)} {...props} />
  ),
);
TableFooter.displayName = "TableFooter";

// Survol doré : la ligne survolée
// se teinte d'un voile or de charte au lieu du gris muted, sur tous les
// tableaux du produit.
// RÉSERVÉ AUX LIGNES CLIQUABLES : une quinzaine de lignes sur
// environ 150 ouvrent quelque chose ; les autres s'allumaient au survol et
// promettaient un clic qui ne faisait rien. Est cliquable la ligne qui porte
// `cursor-pointer` (même convention que `.marque-card`, index.css) ou un
// `onClick` ; elle reçoit aussi un retour à l'appui (le survol n'existe pas
// au toucher).
//
// Décidé ICI, en JS, et non par un variant CSS (`[&.cursor-pointer]:hover:`) :
// tailwind-merge ne reconnaît pas un tel variant comme un `hover:`, il
// gardait les deux classes et le variant, plus spécifique, écrasait le
// survol propre d'un écran (`hover:bg-muted/40` du CRM, de la Base client).
// Ici le défaut reste un `hover:` simple, que la classe d'un écran remplace.
// Une ligne non cliquable n'a pas de survol par défaut, mais garde celui
// qu'un écran lui donne explicitement.
const TableRow = React.forwardRef<HTMLTableRowElement, React.HTMLAttributes<HTMLTableRowElement>>(
  ({ className, ...props }, ref) => {
    const cliquable = props.onClick != null || /(^|\s)cursor-pointer(\s|$)/.test(className ?? "");
    return (
      <tr
        ref={ref}
        className={cn(
          "border-b transition-colors data-[state=selected]:bg-muted",
          cliquable && "hover:bg-accent/[0.08] active:bg-accent/[0.14]",
          className,
        )}
        {...props}
      />
    );
  },
);
TableRow.displayName = "TableRow";

const TableHead = React.forwardRef<HTMLTableCellElement, React.ThHTMLAttributes<HTMLTableCellElement>>(
  ({ className, scope = "col", ...props }, ref) => (
    <th
      ref={ref}
      // `scope="col"` par défaut : sans
      // lui, un lecteur d'écran ne rattache pas une cellule à son en-tête, et
      // un tableau de fonds à quinze colonnes devient une suite de nombres
      // sans nom. Posé ici plutôt que dans chaque écran, comme l'échelle
      // typographique ci-dessous : le produit compte une trentaine de
      // tableaux, et un défaut oublié ne se voit pas à l'oeil.
      // Surchargeable : `scope="row"` reste possible sur un en-tête de ligne.
      scope={scope}
      className={cn(
        // Échelle typographique unique (index.css) : en-tête 12 px, cellule
        // 14 px. Posé ici pour que tous les tableaux du produit s'alignent
        // sans que chaque écran redéclare sa taille.
        //
        // `px-3` et non `px-4` : le padding de shadcn coûtait
        // 32 px PAR COLONNE, soit 384 px sur les tableaux à douze colonnes du
        // CRM et de la base client - de quoi les pousser hors du cadre et
        // forcer un défilement horizontal à 1280 px (mesuré). Le padding
        // VERTICAL ne bouge pas : la hauteur des lignes est inchangée.
        "h-12 px-3 text-left align-middle typo-th [&:has([role=checkbox])]:pr-0",
        className,
      )}
      {...props}
    />
  ),
);
TableHead.displayName = "TableHead";

const TableCell = React.forwardRef<HTMLTableCellElement, React.TdHTMLAttributes<HTMLTableCellElement>>(
  ({ className, ...props }, ref) => (
    // `px-3 py-4` et non `p-4` : voir le commentaire de `TableHead`. La
    // hauteur de ligne reste celle de shadcn, seule la gouttière se resserre.
    <td ref={ref} className={cn("px-3 py-4 align-middle [&:has([role=checkbox])]:pr-0", className)} {...props} />
  ),
);
TableCell.displayName = "TableCell";

const TableCaption = React.forwardRef<HTMLTableCaptionElement, React.HTMLAttributes<HTMLTableCaptionElement>>(
  ({ className, ...props }, ref) => (
    <caption ref={ref} className={cn("mt-4 text-sm text-muted-foreground", className)} {...props} />
  ),
);
TableCaption.displayName = "TableCaption";

export { Table, TableHeader, TableBody,  TableHead, TableRow, TableCell,  };
