/**
 * L'EN-TÊTE D'UNE FENÊTRE DE DOCUMENT, LA MÊME PARTOUT.
 *
 * Toutes les fenêtres de document portent le badge (validé, signé) et un
 * bouton Télécharger, et se ressemblent.
 *
 * Trois fenêtres ouvraient trois dessins pour la même chose : celle du
 * questionnaire portait l'icône, le badge daté et le téléchargement ; celle
 * d'un document réglementaire n'avait que son titre, sans état ni geste ; celle
 * de l'annexe de frais avait un titre et un sous-titre. La ressemblance est
 * désormais dans le code : quatre lignes de gabarit, une seule fois.
 *
 * QUATRE MORCEAUX, TOUJOURS DANS CET ORDRE : l'icône, le nom, l'état daté, les
 * gestes poussés au bord droit.
 */
import type { LucideIcon } from "lucide-react";
import { FileText } from "lucide-react";
import type { ReactNode } from "react";

import { DialogTitle } from "@/components/ui/dialog";
import { BadgeEtatDocument, type EtatPiece } from "@/components/crm/BadgeEtatDocument";

export function EnTeteFenetreDocument({
  titre, icone: Icone = FileText, etat, date, actions,
}: {
  titre: string;
  /** `FileText` par défaut, l'icône des pièces d'un dossier. Le questionnaire
   *  garde la sienne (`ClipboardList`) : elle le distingue à l'ouverture. */
  icone?: LucideIcon;
  /** L'état de la pièce. Absent, la fenêtre n'en montre pas : l'annexe de
   *  frais du contrat ne se signe pas et ne se valide pas, un badge y
   *  inventerait un cycle de vie qu'elle n'a pas. */
  etat?: EtatPiece;
  date?: string | null;
  /** Le téléchargement, et ce que la fenêtre offre en plus. */
  actions?: ReactNode;
}) {
  return (
    /* `pr-9` : la croix de fermeture est posée en absolu dans ce coin
       (`ui/dialog`). Sans la place, le libellé du bouton « Télécharger » passe
       dessous (mesuré au navigateur). */
    <DialogTitle className="flex flex-wrap items-center gap-2.5 pr-9">
      <Icone className="h-5 w-5 shrink-0 text-accent" aria-hidden />
      <span className="min-w-0">{titre}</span>
      {etat && <BadgeEtatDocument etat={etat} date={date} className="font-normal" />}
      {actions && (
        <span className="ml-auto flex shrink-0 items-center gap-2">{actions}</span>
      )}
    </DialogTitle>
  );
}
