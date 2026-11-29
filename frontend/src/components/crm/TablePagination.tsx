import { Button } from "@/components/ui/button";
import { ChevronLeft, ChevronRight } from "lucide-react";

export const PAGE_SIZE = 25;

/** `total` absent : la liste charge, et rien ne se compte (sinon
 *  « Chargement… » et « 0 résultat » s'afficheraient ensemble). */
export function TablePagination({
  total, page, onPageChange, pageSize = PAGE_SIZE,
}: { total: number | undefined; page: number; onPageChange: (p: number) => void; pageSize?: number }) {
  if (total === undefined) return null;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const safePage = Math.min(page, totalPages);
  if (total <= pageSize) {
    return (
      <div className="flex items-center justify-end px-3 py-2 text-xs text-muted-foreground border-t">
        {total} résultat{total > 1 ? "s" : ""}
      </div>
    );
  }
  const start = (safePage - 1) * pageSize + 1;
  const end = Math.min(safePage * pageSize, total);
  return (
    <div className="flex items-center justify-between px-3 py-2 border-t">
      <span className="text-xs text-muted-foreground">{start}-{end} sur {total}</span>
      <div className="flex items-center gap-1">
        {/* Boutons d'icône NOMMÉS : sans nom accessible, ni un lecteur d'écran
            ni un test ne savent lequel des deux est lequel. */}
        <Button aria-label="Page précédente" size="sm" variant="outline" className="h-7 px-2" disabled={safePage <= 1} onClick={() => onPageChange(safePage - 1)}>
          <ChevronLeft className="h-3.5 w-3.5" />
        </Button>
        <span className="text-xs px-2">Page {safePage} / {totalPages}</span>
        <Button aria-label="Page suivante" size="sm" variant="outline" className="h-7 px-2" disabled={safePage >= totalPages} onClick={() => onPageChange(safePage + 1)}>
          <ChevronRight className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  );
}
