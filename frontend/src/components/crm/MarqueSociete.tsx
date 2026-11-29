/**
 * Repère d'entreprise dans les listes où personnes et sociétés cohabitent
 * (Prospects, kanban du pipe).
 *
 * Remplace une ancienne bulle d'avatar : aucune photo ne sera jamais déposée, la
 * pastille ne portait donc que des initiales et disparaît partout. Le pictogramme
 * reste, lui : une raison sociale seule se lit comme un nom de famille.
 *
 * Rend `null` sur une personne physique : le composant se pose sur toutes
 * les lignes, il ne marque que les morales.
 */
import { Building2 } from "lucide-react";
import { cn } from "@/lib/utils";

export function MarqueSociete({ nature, className }: {
  nature?: string | null;
  className?: string;
}) {
  if (nature !== "morale") return null;
  return (
    <Building2
      role="img"
      aria-label="Société"
      className={cn("h-4 w-4 shrink-0 text-muted-foreground", className)}
    />
  );
}
