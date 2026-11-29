/**
 * Le champ nommé et la rangée de champs du BILAN PATRIMONIAL.
 *
 * Partagés : le bloc des revenus suit le même patron que le patrimoine personnel
 * et le patrimoine professionnel. Recopier deux fonctions d'une ligne divergerait
 * au premier ajustement : ce sont elles qui donnent aux six sections du bilan la
 * même grille et la même façon de nommer un champ.
 *
 * À NE PAS CONFONDRE avec `components/societe/champs.tsx` (`Champ`, `Rangee`),
 * qui sert la fiche société : trois colonnes serrées pour un formulaire
 * d'audit, là où le bilan en pose deux à trois selon la largeur.
 */
import { cloneElement, isValidElement, useId, useState } from "react";

import { Label } from "@/components/ui/label";
import { LibelleChampContext } from "@/components/ui/libelle-champ";
import { useCibleChamp } from "@/components/commun/ChampsManquants";

export function FieldRow({ children, className = "" }: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-4 ${className}`}>
      {children}
    </div>
  );
}

export function Field({ label, children, note, champ }: {
  label: string;
  children: React.ReactNode;
  /** La clé du champ indispensable (`completudeBilan`) qu'il porte ; le lien
   *  du détail de complétude le rejoint. Pas de surlignage. */
  champ?: string;
  /** Ce que la saisie a d'inexploitable, sous le champ.
   *
   *  **Un avis, jamais un blocage.** Le bilan s'enregistre de toute façon :
   *  une valeur illisible n'empêche pas la fiche de s'enregistrer, et jamais
   *  un 422 ne bloque tout le bilan pour un caractère. Ce qu'il faut n'est
   *  pas un refus, c'est le SIGNE : sans lui, une date de naissance
   *  `99/99/9999` passerait sous un bandeau « Enregistré », sans un mot. */
  note?: string;
}) {
  /* Le libellé NOMME son champ : sans `htmlFor`, un lecteur d'écran n'entendrait
     que le placeholder, ou rien. Les contrôles du kit lisent cet identifiant
     (`ui/libelle-champ`). */
  const libelleId = useId();
  const noteId = useId();
  /* L'AVIS ATTEND QU'ON AIT QUITTÉ LA CASE : posé à la première frappe, il dirait
     « il manque l'arobase » après une seule lettre, un reproche sur une saisie
     qui n'était pas finie. Le champ encore sous les doigts se tait ; une note
     présente sans que la case ait été touchée (régime matrimonial déduit d'une
     situation, par exemple) s'affiche, elle, d'emblée. */
  const [enSaisie, setEnSaisie] = useState(false);
  const noteVisible = !!note && !enSaisie;
  const cible = useCibleChamp(champ);
  /* La case est DÉSIGNÉE fautive, pas seulement sous-titrée : `aria-invalid`
     et le lien vers la note, sur le contrôle lui-même quand il est unique. */
  const controle = noteVisible && isValidElement<Record<string, unknown>>(children)
    && children.props["aria-invalid"] === undefined
    ? cloneElement(children, { "aria-invalid": true, "aria-describedby": noteId })
    : children;
  return (
    <div
      {...cible}
      className="space-y-1.5"
      onFocusCapture={() => setEnSaisie(true)}
      onBlurCapture={() => setEnSaisie(false)}
    >
      <Label id={libelleId} className="text-xs font-medium text-muted-foreground">{label}</Label>
      <LibelleChampContext.Provider value={libelleId}>
        {controle}
      </LibelleChampContext.Provider>
      {noteVisible && (
        <p id={noteId} role="status" className="typo-erreur-champ">{note}</p>
      )}
    </div>
  );
}
