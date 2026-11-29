/**
 * « AJOUTER » DANS L'EN-TÊTE D'UNE CARTE DU BILAN : le même mot, la même
 * pilule blanche de 28 px, au même endroit, d'un bloc à l'autre. Le titre
 * de la carte porte l'objet ; le nom accessible le précise quand l'écran
 * en montre plusieurs.
 *
 * Présent en « Présentation client » : la fiche y reste modifiable.
 */
import { forwardRef, type ComponentProps } from "react";
import { Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export const BoutonAjouter = forwardRef<HTMLButtonElement, ComponentProps<typeof Button>>(
  ({ children = "Ajouter", className, ...props }, ref) => {
    return (
      <Button ref={ref} type="button" size="sm" variant="outline" className={cn("h-7 text-xs", className)} {...props}>
        <Plus className="h-3.5 w-3.5 mr-1" />{children}
      </Button>
    );
  },
);
BoutonAjouter.displayName = "BoutonAjouter";
