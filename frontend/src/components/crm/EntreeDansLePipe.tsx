/**
 * Faire entrer dans le pipe une personne qui n'y a jamais été.
 *
 * Les fiches créées avec un foyer ou une société arrivent dans Prospects
 * hors pipe : un clic sur « Hors pipe » les fait entrer dans le pipe à
 * l'étape choisie.
 *
 * Un conjoint créé depuis un foyer et une société créée depuis une fiche
 * entrent volontairement SANS opportunité : ce sont des contacts, pas
 * des affaires qu'on travaille. Le jour où le conseiller décide de les
 * travailler, aucun geste ne le disait.
 *
 * LE BADGE EST LE BOUTON, il ne s'y ajoute pas : « Hors pipe » décrivait
 * déjà l'état exactement là où il faut agir. Un bouton de plus à côté aurait
 * fait deux éléments pour une même idée, dans une colonne déjà dense.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { faireEntrerDansLePipe } from "@/lib/api";
import { clesCrm } from "@/hooks/useCrm";
import { ETAPES_PROSPECT, LIBELLES_ETAPE, type EtapeOpportunite } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

/* La prop `nom` a disparu avec le message de confirmation :
   elle ne servait qu'à l'écrire. */
export function EntreeDansLePipe({ personneId }: { personneId: string }) {
  /* LE REFUS SE LIT ICI : il partait en toast, devenu muet, et le geste
     rendait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const qc = useQueryClient();
  const [ouvert, setOuvert] = useState(false);

  const entrer = useMutation({
    mutationFn: (etape: EtapeOpportunite) =>
      faireEntrerDansLePipe(personneId, { etape }),
    onSuccess: () => {
      /* La liste ET le kanban : la personne apparaît dans le second, et
         disparaît du filtre « hors pipe » du premier. N'invalider que la
         liste laisserait une carte manquante au kanban jusqu'au prochain
         rechargement. */
      void qc.invalidateQueries({ queryKey: ["crm", "prospects"] });
      void qc.invalidateQueries({ queryKey: ["crm", "kanban"] });
      void qc.invalidateQueries({ queryKey: clesCrm.journal(personneId) });
    },
    onError: (e) => refus(e, "L'entrée dans le pipe a échoué."),
  });

  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
    <DropdownMenu open={ouvert} onOpenChange={setOuvert}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="marque-badge bg-muted text-muted-foreground inline-flex items-center gap-1 transition-colors hover:bg-muted/70"
          title="Aucune opportunité ouverte. Choisir une étape pour la faire entrer dans le pipe."
          onClick={(e) => e.stopPropagation()}
        >
          {entrer.isPending && <Loader2 className="h-3 w-3 animate-spin" />}
          Hors pipe
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" onClick={(e) => e.stopPropagation()}>
        {/* Les étapes de prospect seulement. Plus de R-1 : c'est le temps
            du lead. */}
        {ETAPES_PROSPECT.map((etape) => (
          <DropdownMenuItem
            key={etape}
            onSelect={() => entrer.mutate(etape)}
          >
            {LIBELLES_ETAPE[etape]}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
      <CompteRendu valeur={compteRendu} />
    </span>
  );
}
