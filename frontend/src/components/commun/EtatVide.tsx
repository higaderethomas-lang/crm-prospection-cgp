/**
 * État vide d'une liste ou d'un bloc : une icône estompée, une phrase, et au
 * besoin un geste. Une seule forme ici, plutôt que le même motif écrit à la main
 * avec des tailles d'icône et des opacités différentes. L'icône est décorative :
 * la phrase porte le sens.
 *
 * SANS ICÔNE, LA FORME DES BLOCS DE LA FICHE : une phrase en 14 px grise, alignée
 * sur les lignes du bloc, qui dit quoi faire ; le geste dessous quand il existe
 * et que l'en-tête de la carte ne le porte pas déjà. Les blocs de la fiche vivent
 * dans des cartes déjà titrées : une grande icône seule y pèserait plus que le
 * contenu.
 */
import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export function EtatVide({ icone: Icone, texte, consigne, action, className, testId }: {
  icone?: LucideIcon;
  texte: ReactNode;
  /** Ce qu'il faut faire, à la suite du constat. */
  consigne?: string;
  action?: ReactNode;
  className?: string;
  testId?: string;
}) {
  if (!Icone) {
    return (
      <div className={cn("space-y-3", className)} data-testid={testId ?? "etat-vide"}>
        <p className="text-sm text-muted-foreground">{texte}{consigne ? ` ${consigne}` : ""}</p>
        {action && <div>{action}</div>}
      </div>
    );
  }
  return (
    <div className={cn("flex flex-col items-center py-8 text-center", className)} data-testid={testId}>
      <Icone className="mb-3 h-10 w-10 text-muted-foreground/40" aria-hidden />
      <p className="text-sm text-muted-foreground">{texte}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
