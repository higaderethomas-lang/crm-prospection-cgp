/**
 * L'adresse demandée n'existe pas.
 *
 * **Dans le gabarit de l'application, et en français.** Une page en
 * anglais (« Oops! Page not found ») rendue hors du gabarit (`padding: 0px`
 * là où toutes les autres surfaces en portent 24, et aucune barre latérale)
 * ferait perdre la navigation au conseiller qui se trompe d'adresse.
 *
 * Elle n'est pas théorique : un chemin plausible mais faux y mène.
 *
 * TROIS CHOIX, et chacun répond à un défaut :
 *
 * 1. **Le français, et le vocabulaire du produit.** « Introuvable » est déjà
 *    le mot des autres surfaces (`CabinetAdmin`, « Cabinet introuvable »).
 * 2. **Le gabarit.** La route `*` est SOUS `AppLayout` dans `App.tsx` :
 *    la barre latérale reste, donc l'erreur d'adresse ne coupe pas de
 *    l'application. C'est le vrai remède ; le reste est de la mise en forme.
 * 3. **`Link` et non `<a href>`.** L'ancre rechargerait l'application
 *    entière, session et caches compris, pour un simple retour au tableau
 *    de bord.
 *
 * Pas de `console.error` : se tromper d'adresse est un geste
 * d'utilisateur, pas une panne.
 */
import { Link, useLocation } from "react-router-dom";
import { ArrowLeft, Compass } from "lucide-react";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  const { pathname } = useLocation();

  return (
    <div className="flex flex-col items-center justify-center gap-4 py-24 text-center">
      <div className="flex h-14 w-14 items-center justify-center rounded-lg bg-accent/10">
        <Compass className="h-8 w-8 text-accent" aria-hidden="true" />
      </div>
      <div className="space-y-1">
        <h1 className="typo-page-title">Page introuvable</h1>
        {/* L'adresse demandée, et non un numéro d'erreur : c'est elle qui dit
            au conseiller ce qu'il a tapé de travers, et c'est elle qu'il
            recopie s'il vient nous le signaler. */}
        <p className="text-sm text-muted-foreground">
          Aucune page ne répond à <span className="font-mono">{pathname}</span>.
        </p>
      </div>
      {/* La destination dans le libellé : « Retour » laisserait croire à la
          page précédente. */}
      <Button asChild variant="ghost" size="sm">
        <Link to="/"><ArrowLeft className="h-4 w-4 mr-1.5" />Retour à l'accueil</Link>
      </Button>
    </div>
  );
}
