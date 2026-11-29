import * as React from "react";

import { cn } from "@/lib/utils";
import { useLibelleChamp } from "@/components/ui/libelle-champ";

type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement>;

const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(({ className, ...props }, ref) => {
  // Nommé par le libellé du champ qui l'entoure.
  const libelle = useLibelleChamp(props);
  // `text-base md:text-sm`, comme `Input` : sous 16 px, Safari
  // iOS zoome la page au focus, et l'écran à 390 px se décalerait.
  return (
    <textarea
      aria-labelledby={libelle}
      className={cn(
        "flex min-h-[80px] w-full rounded-md border border-input bg-background px-3 py-2 text-base ring-offset-background md:text-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      ref={ref}
      {...props}
    />
  );
});
Textarea.displayName = "Textarea";

export { Textarea };
