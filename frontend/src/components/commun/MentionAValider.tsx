import type { ReactNode } from "react";

import { useModePresentation } from "@/components/commun/ModePresentation";

/**
 * Une valeur PROPOSÉE en grisé dans une case (revenu imposable estimé, parts de
 * l'état civil) donnait l'impression d'une case remplie. Sous la case, une petite
 * mention « … · à valider », à la forme du « Rendement calculé : X % · indicatif »
 * de la fenêtre d'assurance vie (`BlocPlacements`) : le CGP vérifie et saisit
 * la valeur avant l'envoi en signature. L'appelant ne la rend que tant que la
 * case est vide ; `aValider` faux garde l'origine seule (une aide sous une case
 * déjà saisie). « à valider » s'adresse au CGP : tu en « Présentation client »,
 * comme le « Valider » de `ValeurProposee`.
 */
export function MentionAValider({ children, testId, aValider = true }: {
  children: ReactNode; testId: string; aValider?: boolean;
}) {
  const presentation = useModePresentation();
  return (
    <p className="text-xs text-muted-foreground" data-testid={testId}>
      {children}
      {aValider && !presentation && <>{" · "}<span className="italic">à valider</span></>}
    </p>
  );
}
