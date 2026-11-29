/**
 * Les squelettes de chargement de la connaissance client : une page ou un bloc qui
 * charge montre la forme de ce qui arrive, pas une roue seule au milieu du vide.
 * La roue reste aux boutons en cours.
 *
 * Le mot « Chargement… » reste dans l'arbre, en `sr-only` : un lecteur
 * d'écran entend toujours ce qui se passe, et `aria-busy` dit que le bloc
 * n'est pas encore lisible. Pas de `role="status"` : il ferait d'un
 * chargement un compte rendu, et les écrans qui cherchent « le » statut
 * affiché le trouveraient.
 */
import { Skeleton } from "@/components/ui/skeleton";

export function SqueletteLignes({ lignes = 3, className = "", libelle = "Chargement…" }: {
  lignes?: number;
  className?: string;
  libelle?: string;
}) {
  return (
    <div aria-busy="true" className={`space-y-2 ${className}`.trim()}>
      <span className="sr-only">{libelle}</span>
      {Array.from({ length: lignes }, (_, rang) => (
        <Skeleton key={rang} className="h-5 w-full" />
      ))}
    </div>
  );
}

/** La fiche personne ou société avant sa première réponse : en-tête, tuiles,
 *  menu et colonne de contenu, aux places qu'ils occuperont. */
export function SqueletteFiche({ tuiles = true }: { tuiles?: boolean }) {
  return (
    <div aria-busy="true" className="space-y-6">
      <span className="sr-only">Chargement…</span>
      <div className="space-y-2">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-8 w-72" />
      </div>
      {tuiles && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {Array.from({ length: 4 }, (_, rang) => (
            <Skeleton key={rang} className="h-[4.5rem] rounded-card" />
          ))}
        </div>
      )}
      <div className="flex flex-col gap-6 lg:flex-row">
        <Skeleton className="hidden h-80 w-56 shrink-0 rounded-card lg:block" />
        <Skeleton className="h-80 flex-1 rounded-card" />
      </div>
    </div>
  );
}
