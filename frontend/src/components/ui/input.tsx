import * as React from "react";

import { cn } from "@/lib/utils";
import { useLibelleChamp } from "@/components/ui/libelle-champ";

const Input = React.forwardRef<HTMLInputElement, React.ComponentProps<"input">>(
  ({ className, type, onWheel, ...props }, ref) => {
    // Nommé par le libellé du champ qui l'entoure.
    const libelle = useLibelleChamp(props);
    return (
      <input
        type={type}
        aria-labelledby={libelle}
        // La molette au survol d'un champ numérique change sa valeur sans
        // qu'on l'ait demandé : un scroll de page au-dessus d'une enveloppe la
        // faisait passer de 2 000 000 à 1 999 000. Le champ perd le focus, la
        // page défile normalement (avec le retrait des flèches dans
        // `index.css`).
        onWheel={(e) => {
          if (type === "number") e.currentTarget.blur();
          onWheel?.(e);
        }}
        className={cn(
          "flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-base ring-offset-background file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 md:text-sm",
          className,
        )}
        ref={ref}
        {...props}
      />
    );
  },
);
Input.displayName = "Input";

export { Input };
