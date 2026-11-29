/**
 * L'ENREGISTREMENT AUTOMATIQUE D'UNE SAISIE : sa cadence et son
 * indicateur en clair. Partagés par la fiche client et par l'état civil
 * d'un membre du foyer (`EtatCivilMembre`) : même mécanique, même rythme,
 * même phrase.
 */
import { Check, Loader2 } from "lucide-react";

/** Délai après la dernière frappe. Assez court pour que « je quitte, c'est
 *  enregistré » soit vrai en pratique, assez long pour ne pas envoyer un PUT
 *  à chaque caractère. */
export const DELAI_SAUVEGARDE_MS = 2000;
/** Réessai automatique après une erreur d'enregistrement. */
export const DELAI_REESSAI_MS = 10000;

export type EtatEnregistrement = "repos" | "modifie" | "en_cours" | "enregistre" | "erreur";

export function IndicateurEnregistrement({ etat }: { etat: EtatEnregistrement }) {
  return (
    <div
      aria-live="polite"
      className="flex h-5 min-w-[11rem] items-center justify-end gap-1.5 text-xs text-muted-foreground"
    >
      {(etat === "modifie" || etat === "en_cours") && (
        <>
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          Enregistrement automatique…
        </>
      )}
      {etat === "enregistre" && (
        <>
          <Check className="h-3.5 w-3.5 text-[hsl(var(--marque-success))]" />
          Enregistré
        </>
      )}
      {etat === "erreur" && (
        <span className="text-destructive">
          Enregistrement impossible : nouvel essai automatique
        </span>
      )}
    </div>
  );
}
