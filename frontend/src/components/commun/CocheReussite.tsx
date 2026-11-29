/**
 * La coche d'une réussite, qui se TRACE à son arrivée.
 *
 * Réservée aux moments rares où quelqu'un attend d'être rassuré : le client
 * du cabinet qui vient de déposer une pièce ou d'envoyer ses réponses. Même
 * dessin que `CheckCircle2` de lucide (rond + coche), pour que l'icône au
 * repos soit celle que l'écran montrait déjà. Le mouvement est dans
 * `index.css` (`coche-reussite`) et s'éteint sous `prefers-reduced-motion`.
 *
 * Elle joue à chaque montage : pour la rejouer, changer sa `key`. `anime`
 * à faux la pose déjà tracée (un état retrouvé, pas une réussite fraîche).
 */
export function CocheReussite({ className = "h-4 w-4", anime = true }: {
  className?: string;
  anime?: boolean;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`${anime ? "coche-reussite " : ""}${className}`}
    >
      <circle cx="12" cy="12" r="10" />
      <path className={anime ? "coche-trait" : undefined} d="m9 12 2 2 4-4" />
    </svg>
  );
}
