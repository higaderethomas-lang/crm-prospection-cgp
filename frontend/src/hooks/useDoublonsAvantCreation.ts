/**
 * Vérifier les doublons avant de créer une personne. L'avertissement s'affiche par
 * `components/crm/AvertissementDoublons` ; le geste reste au conseiller, le
 * bouton devient « Ajouter quand même ».
 */
import { useCallback, useState } from "react";
import { verifierDoublons } from "@/lib/api";
import type { CorrespondanceDoublon, LigneDoublon } from "@/lib/api-types";

/** `null` : rien n'a été vérifié pour la saisie en cours. Un tableau : la
 *  vérification a été faite, et ses correspondances ont été montrées. */
export function useDoublonsAvantCreation() {
  const [correspondances, setCorrespondances] = useState<CorrespondanceDoublon[] | null>(null);
  const oublier = useCallback(() => setCorrespondances(null), []);

  /** Vrai si la création peut partir : rien de semblable, ou l'avertissement
   *  a déjà été montré pour cette saisie. Une vérification en échec ne
   *  bloque pas la saisie : elle n'est qu'un avertissement. */
  const peutCreer = useCallback(
    async (ligne: LigneDoublon, cabinetId?: string): Promise<boolean> => {
      if (correspondances !== null) return true;
      try {
        const { doublons } = await verifierDoublons([ligne], cabinetId);
        const trouvees = doublons[0]?.correspondances ?? [];
        setCorrespondances(trouvees);
        return trouvees.length === 0;
      } catch {
        return true;
      }
    },
    [correspondances],
  );

  return {
    correspondances: correspondances ?? [],
    averti: (correspondances?.length ?? 0) > 0,
    peutCreer,
    oublier,
  };
}
