import { Check } from "lucide-react";

import { Note } from "@/components/commun/Note";

/**
 * L'outil PROPOSE une valeur calculée, le CGP
 * la fait confirmer par le client puis la valide ou la remplace. Une valeur
 * saisie à la main prime toujours : une proposition n'existe que tant que le
 * champ est vide. La ligne est grisée, jamais une alerte.
 */
export function ValeurProposee({ libelle, valeur, onValider, indicatif = false }: {
  libelle: string; valeur: string; onValider: () => void;
  /** Un calcul de sensibilisation (un rendement)
   *  porte la mention « Indicatif ». */
  indicatif?: boolean;
}) {
  return (
    <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground" data-testid="valeur-proposee">
      <span>Proposé : {libelle} <span className="tabular-nums">{valeur}</span></span>
      {indicatif && <span className="italic">Indicatif</span>}
      <Note texte="Valeur calculée par l'outil, à faire confirmer par le client. Valider l'enregistre dans le champ ; une valeur saisie à la main prime toujours.">
        <button
          type="button" onClick={onValider}
          aria-label={`Valider ${libelle} proposé`}
          className="inline-flex items-center gap-1 rounded px-1 text-foreground underline decoration-dotted underline-offset-2 hover:bg-muted"
        >
          <Check className="h-3 w-3" />Valider
        </button>
      </Note>
    </p>
  );
}
