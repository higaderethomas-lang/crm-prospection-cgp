/**
 * Archives de conformité du cabinet (`GET /cabinets/{id}/pieces?etat=archivee`) : les pièces
 * remplacées par une plus récente, plus récentes d'abord, téléchargeables.
 * Le casier judiciaire n'est servi qu'à l'admin, au titulaire et à la personne
 * concernée : le refus 403 du serveur s'écrit sous le tableau.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import BandeauRefus, { refusChargement } from "@/components/commun/BandeauRefus";
import { listerArchives, telechargerPieceCabinet } from "@/lib/api-conformite-cabinet";
import { dateCourte } from "@/lib/formats";

export default function ArchivesCabinet({ cabinetId }: { cabinetId: string }) {
  const { data, isPending, error } = useQuery({
    queryKey: ["conformite-cabinet", cabinetId, "archives"],
    queryFn: () => listerArchives(cabinetId, "archivee"),
  });
  const { compteRendu, refus, effacer } = useCompteRendu();
  /** La pièce en cours de téléchargement : le bouton ne montrait rien pendant les secondes du transfert, et un
   *  second clic téléchargeait la pièce deux fois. */
  const [enCours, setEnCours] = useState<string | null>(null);

  if (isPending && !error) {
    return (
      // Un état nommé, pas un spinner muet : le squelette dit la forme, le texte masqué dit ce qui charge.
      <div role="status" className="space-y-2 py-4">
        <span className="sr-only">Chargement des archives…</span>
        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
      </div>
    );
  }
  const pannes = refusChargement([[error, "Impossible de charger les archives."]]);
  if (pannes.length > 0) return <BandeauRefus messages={pannes} />;
  const elements = data?.elements ?? [];
  if (elements.length === 0) {
    return (
      <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
        Aucune pièce archivée pour le moment.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Pièce</TableHead>
            <TableHead>Déposée le</TableHead>
            <TableHead>Expirait le</TableHead>
            <TableHead>Archivée le</TableHead>
            <TableHead><span className="sr-only">Téléchargement</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {elements.map((p) => (
            <TableRow key={p.piece_id}>
              <TableCell>
                <p className="text-sm font-medium">{p.libelle}</p>
                {p.utilisateur_nom && <p className="text-xs text-muted-foreground">{p.utilisateur_nom}</p>}
              </TableCell>
              <TableCell>{dateCourte(p.depose_le)}</TableCell>
              <TableCell>{dateCourte(p.date_expiration)}</TableCell>
              <TableCell>{dateCourte(p.archivee_le)}</TableCell>
              <TableCell className="text-right">
                <Button
                  size="sm" variant="outline" className="gap-1.5"
                  aria-label={`Télécharger ${p.libelle}${p.utilisateur_nom ? ` - ${p.utilisateur_nom}` : ""}`}
                  disabled={enCours === p.piece_id}
                  aria-busy={enCours === p.piece_id || undefined}
                  onClick={() => {
                    effacer();
                    setEnCours(p.piece_id);
                    telechargerPieceCabinet(cabinetId, p.piece_id, p.nom_fichier)
                      .catch((e: unknown) => refus(e, "Téléchargement de la pièce impossible."))
                      .finally(() => setEnCours(null));
                  }}
                >
                  {enCours === p.piece_id
                    ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    : <Download className="h-3.5 w-3.5" aria-hidden="true" />}
                  Télécharger
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <CompteRendu valeur={compteRendu} />
    </div>
  );
}
