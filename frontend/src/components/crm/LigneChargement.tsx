/**
 * Premier chargement d'un tableau du CRM : des lignes fantômes plutôt
 * qu'une roue seule au centre, comme
 * l'accueil et Analytics. Une seule cellule par ligne, sur toute la largeur :
 * le squelette ne pèse pas sur la largeur des colonnes (tenue à 1280 px).
 * Le mot reste pour les lecteurs d'écran.
 */
import { TableCell, TableRow } from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";

export function LigneChargement({ colonnes, lignes = 3 }: { colonnes: number; lignes?: number }) {
  return (
    <>
      {Array.from({ length: lignes }, (_, i) => (
        <TableRow key={i} aria-hidden={i > 0 || undefined}>
          <TableCell colSpan={colonnes} className="py-3">
            {i === 0 && <span role="status" className="sr-only">Chargement…</span>}
            <Skeleton className="h-5 w-full" />
          </TableCell>
        </TableRow>
      ))}
    </>
  );
}
