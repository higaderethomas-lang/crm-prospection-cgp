/**
 * Filtre de l'onglet Prospects, même patron que FiltreLeads.tsx : un seul
 * bouton à liste déroulante, un seul choix actif à la fois.
 *
 * RÉDUIT AUX ÉTAPES, comme le filtre des leads l'est aux statuts, plus
 * « Signés » : les dossiers sortis du pipe après Rsign, gagnés, qui n'ont pas
 * d'autre écran où se retrouver. Hors du menu : Hors pipe, En pause, Perdus. Ces trois
 * populations sont écartées de la vue par défaut et n'ont donc plus AUCUN
 * chemin d'accès depuis l'écran : acté, pas oublié. Le type garde leurs
 * valeurs, l'écran sait encore les lire si une entrée revient.
 */
import { ListFilter, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { couleurEtape, libelleCourtEtape } from "@/lib/pipe";
import { ETAPES_ORDRE, LIBELLES_ETAPE, type EtapeOpportunite } from "@/lib/api-types";

// « en_pause » : la sortie du pipe qui n'est pas une
// perte, donc une population de plus à isoler, à côté des perdus.
// « hors_pipe » : celles qui n'y sont jamais entrées,
// écartées de la vue par défaut au même titre que les perdus. Sans cette
// entrée de menu, elles n'auraient plus AUCUN chemin d'accès.
// « signes » : les dossiers signés, sortis du pipe après Rsign.
export type EtapeFiltreProspects =
  | EtapeOpportunite | "all" | "perdus" | "en_pause" | "hors_pipe" | "signes";

type Props = {
  etapeFiltre: EtapeFiltreProspects;
  onChoisirEtape: (etape: EtapeFiltreProspects) => void;
};

export function FiltreProspects({ etapeFiltre, onChoisirEtape }: Props) {
  const libelle =
    etapeFiltre === "all"
      ? "Tous"
      : etapeFiltre === "perdus"
        ? "Perdus"
        : etapeFiltre === "en_pause"
          ? "En pause"
          : etapeFiltre === "hors_pipe"
            ? "Hors pipe"
            : etapeFiltre === "signes"
              ? "Signés"
              : libelleCourtEtape(etapeFiltre);

  const actif = etapeFiltre !== "all";

  return (
    <div className="flex items-center gap-1">
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {/* Un filtre posé se voit, et se retire en un geste, comme sur
            FiltreLeads. */}
        <Button
          variant="outline" size="sm"
          className={cn("text-xs gap-1.5", actif && "border-accent bg-accent/5 text-foreground")}
        >
          <ListFilter className="h-3.5 w-3.5" />
          {`Filtrer : ${libelle}`}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuRadioGroup
          value={etapeFiltre}
          onValueChange={(v) => onChoisirEtape(v as EtapeFiltreProspects)}
        >
          <DropdownMenuRadioItem value="all">Tous</DropdownMenuRadioItem>
          {/* LE POINT DE COULEUR DE L'ÉTAPE, celui du kanban et de la
              colonne Étape : avec des libellés nus, rien ne relierait « R2 » choisi ici à la
              pastille de la liste. `couleurEtape` est la source unique. */}
          {ETAPES_ORDRE.map((e) => (
            <DropdownMenuRadioItem key={e} value={e}>
              <span
                className="mr-2 h-2 w-2 shrink-0 rounded-full"
                style={{ background: couleurEtape(e) }}
                aria-hidden="true"
              />
              {LIBELLES_ETAPE[e]}
            </DropdownMenuRadioItem>
          ))}
          <DropdownMenuSeparator />
          <DropdownMenuRadioItem value="signes">Signés</DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
    {actif && (
      <Button
        variant="ghost" size="sm" className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
        aria-label="Retirer le filtre" title="Retirer le filtre"
        onClick={() => onChoisirEtape("all")}
      >
        <X className="h-3.5 w-3.5" />
      </Button>
    )}
    </div>
  );
}
