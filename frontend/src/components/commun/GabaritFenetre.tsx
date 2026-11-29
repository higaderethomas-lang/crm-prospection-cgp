/**
 * LE GABARIT DES FENÊTRES DE SAISIE : actif, bien, crédit, revenu. Une seule
 * largeur, un en-tête et un pied fixes, le contenu qui défile entre les deux.
 *
 * Une fenêtre plus haute que l'écran (888 px de contenu pour 773 visibles à
 * 1280x800) ne défile pas en entier : le pied reste en place (Enregistrer,
 * Annuler toujours visibles) ; seul le corps défile, et la fenêtre ne dépasse
 * jamais 90 % de la hauteur.
 *
 * La fenêtre du revenu prend la largeur des fenêtres d'actif.
 *
 * Un seul style de sous-ajout dans une fenêtre (« + Ajouter un détenteur »,
 * « + Ajouter un prêt », « + Ajouter un versement ») : un lien texte d'un
 * côté, une pilule de l'autre ne se liraient pas comme le même geste.
 */
import type { ReactNode } from "react";
import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { DialogFooter } from "@/components/ui/dialog";

/** La fenêtre : largeur commune, colonne en trois bandes, rien ne défile hors du corps. */
export const FENETRE_SAISIE = "flex max-h-[90vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-3xl";
/** L'en-tête : la marge droite laisse la croix de fermeture hors du titre. */
export const ENTETE_FENETRE = "shrink-0 px-6 pb-4 pr-14 pt-6";
/** Le corps, seul à défiler ; ses marges gardent les anneaux de focus visibles. */
export const CORPS_FENETRE = "min-h-0 flex-1 overflow-y-auto px-6 pb-6 pt-1";
/** Le pied, fixe, séparé du corps par un filet. */
export const PIED_FENETRE = "shrink-0 gap-2 border-t px-6 py-4";

/** Ce qui reste à saisir avant « Enregistrer » : le seul manquant, ou
 *  les deux ; rien quand tout est là. `nature` : « Type » (actif), « Catégorie » (revenu). */
export function resteASaisir(nature: string, natureManque: boolean, montantManque: boolean): string | null {
  if (natureManque && montantManque) return `${nature} et montant à saisir`;
  if (natureManque) return `${nature} à saisir`;
  if (montantManque) return "Montant à saisir";
  return null;
}

/**
 * LE PIED DES FENÊTRES DE SAISIE : un seul pied pour la même famille d'objets
 * (bien, livret, revenu, crédit) : « Supprimer » à gauche, puis à droite
 * l'aide « ... à saisir », « Annuler », « Enregistrer ».
 * Un bouton sans objet est absent, sa place reste la même (la colonne de
 * gauche est toujours posée) : l'appelant dit lesquels s'offrent.
 *
 * - `surSupprimer` : le clic sur « Supprimer » (l'appelant ouvre sa
 *   confirmation) ; l'appelant l'omet sur un objet neuf. Le pied le masque
 *   lui-même en lecture seule.
 * - `surAnnuler` : absent, pas d'« Annuler » (ligne d'actif existante
 *   complète : sa saisie est déjà écrite au fil de l'eau).
 * - `lectureSeule` : « Fermer » seul, à la place d'« Enregistrer ».
 *
 * En « Présentation client », le pied est le même (la fiche reste
 * modifiable devant le client).
 */
export function PiedFenetre({
  surSupprimer, surAnnuler, surEnregistrer, enregistrable = true, aSaisir = null, idAide, lectureSeule = false,
}: {
  surSupprimer?: () => void;
  surAnnuler?: () => void;
  /** « Enregistrer », ou « Fermer » en lecture seule. */
  surEnregistrer: () => void;
  enregistrable?: boolean;
  /** Ce qui manque encore (`resteASaisir`) ; rien quand tout est là. */
  aSaisir?: string | null;
  /** L'identifiant de l'aide, que « Enregistrer » cite (`aria-describedby`). */
  idAide: string;
  lectureSeule?: boolean;
}) {
  const aide = !lectureSeule && aSaisir ? aSaisir : null;
  return (
    <DialogFooter className={`${PIED_FENETRE} sm:justify-between`} data-testid="pied-fenetre">
      <div data-testid="pied-gauche">
        {surSupprimer && !lectureSeule && (
          <Button type="button" variant="ghost" className="text-muted-foreground" onClick={surSupprimer}>
            <Trash2 aria-hidden className="mr-1.5 h-3.5 w-3.5" />Supprimer
          </Button>
        )}
      </div>
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center" data-testid="pied-droite">
        {aide && <span id={idAide} className="text-xs text-muted-foreground">{aide}</span>}
        {surAnnuler && !lectureSeule && (
          <Button type="button" variant="outline" onClick={surAnnuler}>Annuler</Button>
        )}
        {lectureSeule
          ? <Button type="button" onClick={surEnregistrer}>Fermer</Button>
          : (
            <Button
              type="button" disabled={!enregistrable} aria-describedby={aide ? idAide : undefined}
              onClick={surEnregistrer}
            >
              Enregistrer
            </Button>
          )}
      </div>
    </DialogFooter>
  );
}

/** Un sous-ajout dans une fenêtre : « + Ajouter un détenteur », un prêt, un versement. */
export function SousAjout({ children, onClick, "aria-label": ariaLabel }: {
  children: ReactNode;
  onClick: () => void;
  "aria-label"?: string;
}) {
  return (
    <button
      type="button" aria-label={ariaLabel} onClick={onClick} data-sous-ajout
      className="-mx-2 inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-xs font-medium text-primary transition-[color,background-color,transform] duration-150 ease-out hover:bg-primary/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring active:scale-[0.97]"
    >
      <Plus aria-hidden className="h-3.5 w-3.5" />{children}
    </button>
  );
}
