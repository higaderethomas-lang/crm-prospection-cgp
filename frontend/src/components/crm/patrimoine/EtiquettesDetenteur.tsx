/**
 * LE DÉTENTEUR EN ÉTIQUETTES, dans la fenêtre d'un
 * actif, juste après le montant (et non plus à l'extrême droite, où le CGP
 * oubliait de le modifier) : les personnes du foyer par leur prénom (couples de
 * même sexe : jamais « Monsieur / Madame » en dur), « Commun » quand la nature
 * de l'actif le permet (`lib/detenteur`), puis « Enfant ▾ », un
 * menu des enfants rattachés, pour un contrat au nom d'un enfant.
 */
import type { ReactNode } from "react";
import { Baby, ChevronDown } from "lucide-react";

import { Button } from "@/components/ui/button";
import { PASTILLE_ETEINTE, PASTILLE_FOCUS, PASTILLE_RETENUE } from "@/lib/pastilles";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export type EtiquetteChoix<C extends string> = { cle: C; libelle: string };
/** Un enfant proposé : son rang dans la liste et sa clé, si elle existe déjà. */
export type EnfantChoix = { rang: number; prenom: string; cle: string | null };


/** Le champ « Détenteur » de la grille d'une fenêtre : un groupe d'étiquettes,
 *  pas un `label` (`Champ` en est un, et un groupe de boutons n'a pas à s'y loger). */
export function ChampDetenteur({ children }: { children: ReactNode }) {
  return (
    <div className="space-y-1.5" data-testid="champ-detenteur">
      {/* Le libellé de `Champ`, à la classe près : même hauteur sur la rangée. */}
      <span className="block text-xs text-muted-foreground font-medium leading-none">Détenteur</span>
      {children}
    </div>
  );
}

export function EtiquettesDetenteur<C extends string>({
  options, enfants, cible, surChoix, surEnfant,
}: {
  options: EtiquetteChoix<C>[];
  enfants: EnfantChoix[];
  /** La cible retenue ; `null` = rien de tranché, aucune étiquette allumée. */
  cible: string | null;
  surChoix: (cle: C) => void;
  /** L'enfant choisi, par son rang : l'appelant lui donne une clé stable s'il n'en a pas. */
  surEnfant: (rang: number) => void;
}) {
  const enfantRetenu = enfants.find((e) => e.cle !== null && e.cle === cible);
  return (
    <div role="group" aria-label="Détenteur" className="flex min-h-9 flex-wrap items-center gap-1">
      {options.map((option) => (
        <button
          key={option.cle} type="button" aria-pressed={cible === option.cle}
          onClick={() => surChoix(option.cle)}
          className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${PASTILLE_FOCUS} ${cible === option.cle ? PASTILLE_RETENUE : PASTILLE_ETEINTE}`}
        >
          {option.libelle}
        </button>
      ))}
      {enfants.length > 0 && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              /* Un déclencheur de menu : pas d'`aria-pressed` (rôle contradictoire) ;
                 l'enfant retenu se dit dans le nom et `data-retenu`. */
              type="button" variant="ghost" data-retenu={enfantRetenu ? "oui" : undefined}
              aria-label={enfantRetenu ? `Enfant : ${enfantRetenu.prenom}` : "Enfant"}
              className={`h-auto gap-1 rounded-full border px-2.5 py-1 text-xs font-medium ${PASTILLE_FOCUS} ${enfantRetenu ? PASTILLE_RETENUE : PASTILLE_ETEINTE}`}
            >
              {enfantRetenu && <Baby aria-hidden className="h-3 w-3" />}
              {enfantRetenu ? enfantRetenu.prenom : "Enfant"}
              <ChevronDown aria-hidden className="h-3 w-3" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            {enfants.map((enfant) => (
              <DropdownMenuItem key={enfant.rang} onSelect={() => surEnfant(enfant.rang)}>{enfant.prenom}</DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
}
