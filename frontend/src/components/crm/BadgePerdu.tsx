/**
 * Cellule Étape d'une ligne perdue de la liste Prospects :
 * l'issue de la perte quand elle est connue,
 * « Perdu » seul sur les pertes antérieures aux champs, et le commentaire
 * de perte dessous, tronqué avec le texte complet en infobulle.
 */
import { LIBELLES_ISSUE_PERTE, type IssuePerte } from "@/lib/api-types";

export function BadgePerdu({ issue, commentaire }: {
  issue: IssuePerte | null;
  commentaire: string | null;
}) {
  return (
    <div className="space-y-1">
      <span className="marque-badge marque-badge-destructive text-xs">
        {issue ? LIBELLES_ISSUE_PERTE[issue] : "Perdu"}
      </span>
      {commentaire && (
        <p
          className="text-xs text-muted-foreground truncate max-w-[220px]"
          title={commentaire}
        >
          {commentaire}
        </p>
      )}
    </div>
  );
}
