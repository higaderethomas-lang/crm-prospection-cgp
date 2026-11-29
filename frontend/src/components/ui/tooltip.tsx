import * as React from "react";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";

import { cn } from "@/lib/utils";

const TooltipProvider = TooltipPrimitive.Provider;

const Tooltip = TooltipPrimitive.Root;

const TooltipTrigger = TooltipPrimitive.Trigger;

/**
 * Le contenu part dans un **portail**.
 *
 * Sans lui, Radix rend l'infobulle là où le déclencheur se trouve, donc à
 * l'intérieur des conteneurs qui la portent. Un tableau enveloppé d'un
 * `overflow-x-auto` - c'est le cas de tous les tableaux larges du produit -
 * découpe alors tout ce qui déborde : l'infobulle s'ouvrirait bel et bien,
 * au-dessus de la ligne d'en-tête, hors du cadre visible. Au survol, rien
 * n'apparaîtrait.
 *
 * Le portail la sort dans le `body`, où plus aucun overflow ne la coupe. La
 * position reste calculée par rapport au déclencheur.
 */
const TooltipContent = React.forwardRef<
  React.ElementRef<typeof TooltipPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof TooltipPrimitive.Content>
>(({ className, sideOffset = 4, ...props }, ref) => (
  <TooltipPrimitive.Portal>
    <TooltipPrimitive.Content
      ref={ref}
      sideOffset={sideOffset}
      className={cn(
        "z-50 overflow-hidden rounded-md border border-[color:var(--verre-bord)] bg-popover px-3 py-1.5 text-sm text-popover-foreground shadow-menu origin-[--radix-tooltip-content-transform-origin] data-[state=instant-open]:animate-none animate-in fade-in-0 zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2",
        className,
      )}
      {...props}
    />
  </TooltipPrimitive.Portal>
));
TooltipContent.displayName = TooltipPrimitive.Content.displayName;

export { Tooltip, TooltipTrigger, TooltipContent, TooltipProvider };
