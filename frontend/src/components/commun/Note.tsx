import type { ReactNode } from "react";

import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

/**
 * UNE TOUTE PETITE NOTE AU SURVOL : dit en une
 * ou deux phrases à quoi sert le bouton, le badge ou la tuile qu'elle
 * enveloppe. Le déclencheur reste l'élément d'origine (`asChild`) : la note
 * s'ouvre aussi au clavier, au focus. Sert à expliquer, pas à décorer : une
 * note par élément dont le rôle n'est pas évident.
 */
export function Note({ texte, children, cote = "top" }: {
  texte: string;
  children: ReactNode;
  cote?: "top" | "bottom" | "left" | "right";
}) {
  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger asChild>{children}</TooltipTrigger>
        <TooltipContent side={cote} className="max-w-xs text-xs leading-snug">{texte}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
