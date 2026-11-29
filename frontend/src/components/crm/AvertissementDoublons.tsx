/**
 * Avertissement avant de créer une personne qui existe peut-être déjà
 * (sans lui, « Ajouter un prospect » créait une fiche à côté du lead du même nom,
 * sans un mot).
 *
 * Le geste reste au conseiller : le bouton devient « Ajouter quand même »
 * (`hooks/useDoublonsAvantCreation`). Fusionner les deux fiches n'est pas
 * prévu.
 */
import type { CorrespondanceDoublon } from "@/lib/api-types";
import { phraseCorrespondance } from "@/lib/doublons";

export function AvertissementDoublons({
  correspondances,
}: {
  correspondances: CorrespondanceDoublon[];
}) {
  if (correspondances.length === 0) return null;
  return (
    <div role="alert" className="p-3 rounded-lg border border-[hsl(var(--marque-warning))] bg-[hsl(var(--marque-warning)/0.12)] text-xs space-y-1">
      <p className="font-medium">
        {correspondances.length > 1
          ? "Ces fiches ressemblent à la saisie :"
          : "Cette fiche ressemble à la saisie :"}
      </p>
      <ul className="list-disc pl-4 text-muted-foreground">
        {correspondances.map((c) => <li key={c.personne_id}>{phraseCorrespondance(c)}</li>)}
      </ul>
    </div>
  );
}
