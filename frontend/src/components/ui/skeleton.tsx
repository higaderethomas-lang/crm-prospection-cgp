import * as React from "react";

import { noterSqueletteDemonte } from "@/lib/mouvement";
import { cn } from "@/lib/utils";

function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  /* Le squelette note son départ : le contenu qui le remplace dans le même
     rendu peut alors monter en fondu (`fondreApresSquelette`). Effet de mise
     en page, pas `useEffect` : son nettoyage doit passer avant la pose des
     refs du contenu. */
  React.useLayoutEffect(() => noterSqueletteDemonte, []);
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} {...props} />;
}

export { Skeleton };
