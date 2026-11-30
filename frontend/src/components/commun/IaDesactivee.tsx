/**
 * Ce qu'un geste d'IA dit quand aucune clé Mistral n'est utilisable : l'IA
 * est facultative, le geste se dit désactivé et renvoie vers Réglages, où la
 * clé se pose. Même phrase partout (analyse d'un rendez-vous, lecture d'une
 * pièce), pour qu'un conseiller la reconnaisse d'un écran à l'autre.
 */
import { Link } from "react-router-dom";
import { LIEN_REGLAGES_IA } from "@/lib/chemins";

export function IaDesactivee({ quoi, className }: {
  /** Ce qui est désactivé, en tête de phrase : « Analyse par IA ». */
  quoi: string;
  className?: string;
}) {
  return (
    <p className={className ?? "text-xs text-muted-foreground"}>
      {quoi} désactivée : aucune clé Mistral.{" "}
      <Link to={LIEN_REGLAGES_IA} className="underline">
        Poser la clé dans Réglages
      </Link>
      .
    </p>
  );
}
