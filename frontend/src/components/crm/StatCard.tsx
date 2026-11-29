/**
 * Tuile de statistique partagée par les onglets CRM. Extraite de CRM.tsx.
 */
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { Users } from "lucide-react";

/** Pastille d'icône NEUTRE : les teintes d'état (warning, success) ne
 *  servent pas de décor, une tuile ordinaire en orange d'alerte ne signale
 *  rien. Les
 *  teintes d'état restent aux états (retard, pièce manquante). */
export const PASTILLE_NEUTRE = "bg-muted text-muted-foreground";

export function StatCard({ label, value, icon: Icon, badge, chargement, perime }: {
  label: string;
  value: string;
  icon: typeof Users;
  badge: string;
  chargement?: boolean;
  /** La valeur affichée vient de la requête précédente, la suivante arrive
   *  (`isPlaceholderData`) : atténuée, jamais remplacée par un
   *  indicateur de chargement. */
  perime?: boolean;
}) {
  return (
    // `h-full` : une tuile posée dans un enveloppant (le bouton de « Gels
    // à lever ») prend la hauteur de la rangée comme ses voisines, qui
    // sont étirées par la grille.
    <Card className="marque-card h-full">
      {/* LE LIBELLÉ PASSE À LA LIGNE, IL NE SE COUPE PAS : six tuiles dans un
          cadre de 974 px (1280 px, barre dépliée) ne laissent que 67 px au
          libellé, qui se tronquerait (« PATRIMOINE DÉ... ») jusqu'à 1440 px
          et au téléphone. Un libellé tronqué ne dit plus ce que le chiffre compte. Le bloc de texte est plus haut que l'icône : un
          libellé sur deux lignes ne décale pas la valeur sous celles des
          tuiles voisines, seule l'icône se recentre. Pour cela le bloc de
          texte occupe toute la hauteur de la tuile (étirée par la rangée) et
          pose le chiffre en bas : centré, il descendait de 16 px dans la
          tuile au libellé sur deux lignes. */}
      <CardContent className="p-4 flex h-full items-center gap-3">
        <div className={`h-10 w-10 rounded-lg flex items-center justify-center shrink-0 ${badge}`}><Icon className="h-5 w-5" /></div>
        {/* LE LIBELLÉ AU-DESSUS DU CHIFFRE, partout : les mêmes montants ne
            se lisent pas dans deux ordres selon l'écran. Le chargement
            prend la place du chiffre en squelette. */}
        <div className="flex min-w-0 flex-col justify-end self-stretch">
          <p className="marque-stat-label break-words">{label}</p>
          {chargement ? (
            <Skeleton className="mt-1 h-8 w-20" />
          ) : (
            <p className={cn(
              "marque-stat-value [overflow-wrap:anywhere] transition-opacity duration-150",
              perime && "opacity-60",
            )}>{value}</p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
