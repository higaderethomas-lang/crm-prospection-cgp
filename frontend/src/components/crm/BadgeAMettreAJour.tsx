/**
 * « À mettre à jour » : un DER ou une lettre de mission signé avant le
 * dernier changement de statut du cabinet (CIF, COA, association,
 * indépendance). Le serveur le calcule (`a_mettre_a_jour`) ; c'est un
 * signal, jamais un blocage : le CGP le refait signer quand il revoit le
 * client.
 */
import { cn } from "@/lib/utils";

export const LIBELLE_A_METTRE_A_JOUR = "À mettre à jour";

export function BadgeAMettreAJour({ className }: { className?: string }) {
  return (
    <span
      className={cn("marque-badge marque-badge-warning text-xs whitespace-nowrap", className)}
      title="Signé avant le dernier changement de statut du cabinet : à refaire signer."
      data-testid="badge-a-mettre-a-jour"
    >
      {LIBELLE_A_METTRE_A_JOUR}
    </span>
  );
}
