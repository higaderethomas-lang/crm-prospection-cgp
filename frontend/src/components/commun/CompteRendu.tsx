/**
 * Ce que le dernier geste a fait, écrit à l'endroit où il a été cliqué.
 *
 * **Le remplaçant des toasts, et non leur retour.** Les deux hôtes de toasts
 * ont été retirés d'`App.tsx` : plus aucune pop-up, erreurs comprises. Les
 * appels `toast.error` sont restés inertes, si bien qu'une action refusée par
 * le serveur ne laissait plus rien à l'écran et que le bouton avait l'air
 * cassé. Le remède est extrait ici parce qu'il se recopie sur une centaine de surfaces, et que deux copies
 * divergent au premier ajustement de teinte.
 *
 * **Quand écrire un succès, et quand se taire.** Un refus s'écrit toujours :
 * sans lui, le geste est muet et rien ne dit pourquoi. Un succès ne s'écrit
 * **que si le geste ne laisse aucune trace visible** : une relance partie par
 * mail, un envoi. Quand la liste se réordonne, que la carte change d'état ou
 * qu'une ligne disparaît, le résultat est déjà à l'écran et une phrase de plus
 * serait le métacommentaire que le produit ne veut pas.
 */
import { useCallback, useRef, useState } from "react";
import { messageErreur } from "@/lib/erreurs";
import { useRegionVivanteDiscrete } from "@/components/commun/regionVivante";

export type CompteRenduValeur = { ton: "fait" | "refus"; phrase: string } | null;

export function useCompteRendu() {
  const [compteRendu, setCompteRendu] = useState<CompteRenduValeur>(null);
  /* `useCallback` sur les trois : elles partent en dépendance d'`useEffect`
     chez les appelants (« un geste neuf efface le compte rendu du précédent »),
     et une identité neuve à chaque rendu y relancerait l'effet en boucle. */
  const fait = useCallback(
    (phrase: string) => setCompteRendu({ ton: "fait", phrase }),
    [],
  );
  /* Le refus passe par `messageErreur`, jamais par un texte écrit ici : c'est
     lui qui rend la phrase du serveur (409, 503) et qui détaille un 422 champ
     par champ. Le `defaut` ne sert que si l'erreur n'est pas une `ApiError`. */
  const refus = useCallback(
    (e: unknown, defaut: string, libelles?: Record<string, string>) =>
      setCompteRendu({ ton: "refus", phrase: messageErreur(e, defaut, libelles) }),
    [],
  );
  const effacer = useCallback(() => setCompteRendu(null), []);
  return { compteRendu, fait, refus, effacer };
}

export default function CompteRendu({
  valeur,
  className = "",
}: {
  valeur: CompteRenduValeur;
  className?: string;
}) {
  /* LA RÉGION VIVANTE EXISTE AVANT SA PHRASE : un
     `role="status"` monté EN MÊME TEMPS que son texte n'est pas annoncé par
     la plupart des lecteurs d'écran, qui n'écoutent que les changements
     d'une région déjà présente. Vide, elle reste dans l'arbre en `sr-only` :
     aucune place prise, aucune marge de l'appelant appliquée.

     Le MÊME `<p>` aux deux états : React garde le noeud et n'y écrit que la
     phrase, c'est ce changement-là qu'on entend. Vide, il ne porte que
     `aria-live` et pas encore `role="status"` : un statut sans phrase n'a
     rien à nommer, et les écrans qui cherchent « le » statut affiché n'en
     trouvent pas un fantôme par carte.

     Vide EN TÊTE d'une pile `space-y-*`, il se masque (`hidden`) pour ne pas
     décaler le premier vrai bloc : voir `regionVivante`. */
  const ref = useRef<HTMLParagraphElement>(null);
  useRegionVivanteDiscrete(ref, !valeur);
  if (!valeur) {
    return <p ref={ref} aria-live="polite" className="sr-only" />;
  }
  return (
    <p
      ref={ref}
      role="status"
      aria-live="polite"
      className={`text-xs ${
        valeur.ton === "refus" ? "text-destructive" : "text-muted-foreground"
      } ${className}`.trim()}
    >
      {valeur.phrase}
    </p>
  );
}
