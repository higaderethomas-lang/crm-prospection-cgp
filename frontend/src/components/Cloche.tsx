import { useState } from "react";
import { Bell } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  listerNotifications,
  marquerLue,
  toutMarquerLu,
  type Notification,
} from "@/lib/api-notifications";
import { delaiDepuis } from "@/lib/formats";

const CLE = ["notifications"] as const;

/**
 * La cloche de l'en-tête : la liste des alertes en haut à droite. Pastille = compteur
 * serveur `non_lues` (masquée à 0, « 9+ » au-delà de 9) ; la liste montre les
 * alertes récentes, les non lues en gras avec un point. Rafraîchie toutes les
 * 5 minutes : l'alerteur tourne une fois par jour, pas besoin de plus vif.
 */
export function Cloche() {
  const [ouverte, setOuverte] = useState(false);
  const navigate = useNavigate();
  const client = useQueryClient();
  const { data } = useQuery({
    queryKey: CLE,
    queryFn: listerNotifications,
    refetchInterval: 300_000,
  });
  const invalider = () => client.invalidateQueries({ queryKey: CLE });
  const lire = useMutation({ mutationFn: marquerLue, onSuccess: invalider });
  const toutLire = useMutation({ mutationFn: toutMarquerLu, onSuccess: invalider });

  const nonLues = data?.non_lues ?? 0;
  const elements = data?.elements ?? [];

  async function ouvrir(n: Notification) {
    // Déjà lue : pas d'appel inutile, on navigue seulement.
    if (!n.lue_le) {
      try {
        await lire.mutateAsync(n.id);
      } catch {
        // Marquer lue ne doit pas bloquer l'accès à la page visée.
      }
    }
    setOuverte(false);
    if (n.lien) navigate(n.lien);
  }

  return (
    <Popover open={ouverte} onOpenChange={setOuverte}>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="relative h-11 w-11"
          aria-label={nonLues > 0 ? `Alertes (${nonLues} ${nonLues > 1 ? "non lues" : "non lue"})` : "Alertes"}
        >
          <Bell className="h-4 w-4" />
          {nonLues > 0 && (
            <span
              data-testid="cloche-pastille"
              className="pastille-arrive absolute right-1 top-1 min-w-4 rounded-full bg-destructive px-1 text-[0.6875rem] font-semibold leading-4 text-destructive-foreground" /* typo-micro : pastille (compteur de 16 px sur la cloche) */
            >
              {nonLues > 9 ? "9+" : nonLues}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-96 p-0">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <span className="text-sm font-medium">Alertes</span>
          {nonLues > 0 && (
            <Button
              variant="ghost"
              size="sm"
              disabled={toutLire.isPending}
              onClick={() => toutLire.mutate()}
            >
              Tout marquer comme lu
            </Button>
          )}
        </div>
        {elements.length === 0 ? (
          <p className="px-3 py-6 text-center text-sm text-muted-foreground">Aucune alerte.</p>
        ) : (
          <ul className="max-h-96 overflow-y-auto">
            {elements.map((n) => (
              <li key={n.id}>
                <button
                  type="button"
                  onClick={() => void ouvrir(n)}
                  className="flex w-full gap-2 border-b px-3 py-2 text-left transition-colors last:border-b-0 hover:bg-muted/50 active:bg-muted focus-visible:bg-muted/50 focus-visible:outline-none"
                >
                  {/* Point « non lu » en vert de charte : en
                      rouge, chaque alerte se lisait comme une erreur, en plus
                      de la pastille de compte. `active:` : retour à l'appui,
                      le survol n'existe pas au toucher. */}
                  <span
                    aria-hidden
                    className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.lue_le ? "bg-transparent" : "bg-primary"}`}
                  />
                  <span className="min-w-0 flex-1">
                    <span className={`block text-sm [overflow-wrap:anywhere] ${n.lue_le ? "" : "font-semibold"}`}>
                      {n.titre}
                    </span>
                    <span className="block text-xs text-muted-foreground [overflow-wrap:anywhere]">{n.corps}</span>
                    <span className="block text-xs text-muted-foreground">
                      {delaiDepuis(n.created_at)}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
