/**
 * Rail secondaire des Réglages : une entrée
 * par carte existante, groupée sous le titre de famille de son onglet.
 *
 * Le motif : piste de 232 px, titre de famille en petites capitales
 * espacées et NON cliquable (il classe, il ne mène nulle part), entrées de
 * 40 px minimum, `aria-current="page"` sur l'entrée active avec un fond
 * plus marqué que celui du survol, rail `sticky`. En Tailwind et jetons de
 * la charte (`accent`, `muted-foreground`, `border`).
 *
 * PAS D'ICÔNE PAR ENTRÉE : les rubriques sont des
 * blocs du MÊME écran (Réglages), la même icône répétée n'apprendrait rien,
 * et il faudrait en inventer une par carte, jusqu'à « Hypothèses du bilan ».
 */
import { cn } from "@/lib/utils";

export interface EntreeRail {
  id: string;
  libelle: string;
}

export function RailReglages({
  titre, entrees, courante, onChoisir,
}: {
  titre: string;
  entrees: EntreeRail[];
  courante: string;
  onChoisir: (id: string) => void;
}) {
  return (
    /* Collé à `top-0`, comme le menu de fiche :
       le collage se compte depuis le bord intérieur du cadre qui défile, sa
       gouttière déjà déduite ; `top-6` la comptait deux fois (collé à 104 px
       au lieu de 80, plus bas que le menu de fiche). */
    <nav aria-label="Rubriques des réglages" className="min-w-0 lg:sticky lg:top-0">
      <div className="grid min-w-0 gap-0.5">
        <span className="px-2.5 pb-1.5 typo-micro font-medium uppercase tracking-wider text-muted-foreground">
          {titre}
        </span>
        {entrees.map((entree) => (
          <button
            key={entree.id}
            type="button"
            aria-current={entree.id === courante ? "page" : undefined}
            onClick={() => onChoisir(entree.id)}
            className={cn(
              "flex min-h-10 min-w-0 items-center rounded-md px-2.5 py-2 text-left text-sm transition-colors",
              entree.id === courante
                ? "bg-accent/15 font-medium text-foreground"
                : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
            )}
          >
            <span className="min-w-0 truncate">{entree.libelle}</span>
          </button>
        ))}
      </div>
    </nav>
  );
}
