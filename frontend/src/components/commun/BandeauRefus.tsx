/**
 * CE QUI N'A PAS PU ÊTRE CHARGÉ, en tête d'écran.
 *
 * **Le remplaçant de `useToastErreur`.** Ce hook posait un `toast.error` sur
 * l'`error` d'une query ; les hôtes de toasts ont été retirés d'`App.tsx`,
 * il est donc muet. Un chargement en échec est le silence
 * le plus trompeur du front : la page se rend, le tableau est vide, et rien ne
 * distingue « le serveur n'a pas répondu » de « il n'y a rien à montrer ». Le
 * conseiller lit une liste vide comme un fait.
 *
 * **Un bandeau et non une phrase par query** : une page en porte jusqu'à onze
 * (`pages/CRM`), et une panne réseau les fait toutes tomber ensemble. Onze
 * lignes rouges diraient onze fois la même panne. Les messages sont dédupliqués
 * et empilés dans un seul cadre.
 *
 * Il reste à l'écran tant que la query n'a pas repris : c'est ce que le toast
 * ne faisait pas, il s'effaçait au bout de quelques secondes en laissant un
 * tableau vide sans explication.
 */
import { AlertTriangle } from "lucide-react";
import { messageErreur } from "@/lib/erreurs";

/**
 * Les messages des chargements en échec, dans l'ordre des paires reçues.
 *
 * Fonction pure et non hook : elle se recalcule à chaque rendu depuis les
 * `error` de React Query, qui portent déjà l'état. Un `useEffect` ici
 * relancerait sur l'identité du tableau littéral passé par l'appelant.
 */
export function refusChargement(paires: Array<[unknown, string]>): string[] {
  const messages = paires
    .filter(([erreur]) => Boolean(erreur))
    .map(([erreur, defaut]) => messageErreur(erreur, defaut));
  return [...new Set(messages)];
}

export default function BandeauRefus({
  messages,
  className = "",
}: {
  messages: string[];
  className?: string;
}) {
  if (messages.length === 0) return null;
  return (
    <div
      role="alert"
      className={`flex items-start gap-3 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm ${className}`.trim()}
    >
      <AlertTriangle className="h-4 w-4 shrink-0 text-destructive" />
      <div className="flex-1 space-y-1">
        {messages.map((message) => (
          <p key={message}>{message}</p>
        ))}
      </div>
    </div>
  );
}
