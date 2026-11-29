/**
 * Ligne d'erreur de tableau, partagée par les onglets CRM. `messageErreur`
 * vient de `lib/erreurs`, le helper unique.
 */
import { TableCell, TableRow } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { messageErreur } from "@/lib/erreurs";

// Une liste en erreur n'affiche jamais l'état vide métier. LE GESTE SUR PLACE :
// « Réessayez dans un instant » s'accompagne d'un bouton. `onReessayer` est
// facultatif : sans lui, la ligne reste muette.
export function LigneErreur({ colonnes, erreur, onReessayer }: {
  colonnes: number;
  erreur: unknown;
  onReessayer?: () => void;
}) {
  return (
    <TableRow>
      <TableCell colSpan={colonnes} className="text-center text-destructive py-8">
        Erreur de chargement - {messageErreur(erreur, "Réessayez dans un instant.")}
        {onReessayer && (
          <Button variant="outline" size="sm" className="ml-3 h-7" onClick={onReessayer}>
            Réessayer
          </Button>
        )}
      </TableCell>
    </TableRow>
  );
}
